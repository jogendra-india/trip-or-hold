"""A small steam power unit: drum boiler, turbine, condenser, feedwater and lube oil.

This is textbook mass and energy bookkeeping with plain controllers on top. It
is made for testing AI agents. It is not a model of any real plant, it is not
operator training, and it must not be used to control anything.

Units: MW, kg/s, MPa (steam side), kPa (condenser), C, mm (drum level), seconds.
"""

import copy
from dataclasses import dataclass, field

from . import steam

DT = 2.0  # seconds per step

DESIGN_MW = 200.0
H_LIVE = 3445.0      # kJ/kg at 13 MPa, 540 C
CP_LIVE = 2.65       # kJ/kgK near 540 C
H_FEED = 763.0       # kJ/kg, saturated water at 1 MPa (feed tank)
H_EXTRACT = 2867.0   # kJ/kg, steam bled to the feed tank at 1 MPa
BOILER_EFF = 0.88
GENERATOR_EFF = 0.985
SH_SHARE = 0.319     # share of absorbed heat that goes to the superheater
DRUM_STORE = 3.3e6   # kJ per MPa, water plus metal
DRUM_AREA = 25.0     # m2 of water surface
CW_FLOW = 7400.0     # kg/s
CW_NTU = 1.17
CP_WATER = 4.18
PUMP_CAP = 240.0     # kg/s, one feed pump


@dataclass
class Faults:
    """What is physically wrong right now. Zero or one means healthy."""

    tube_leak: float = 0.0        # kg/s of drum water into the furnace
    drain_leak: float = 0.0       # kg/s of drum water through the drain valve
    soot_steam: float = 0.0       # kg/s to the soot blowers
    suction: float = 1.0          # feed suction line, 1 = clear
    feed_pump_a: float = 1.0
    cw_pump_a: float = 1.0
    air_ingress: float = 0.0      # multiples of what one ejector can remove
    river_rise: float = 0.0       # C above design
    late_burn: float = 0.0        # share of heat released too late in the gas path
    fuel_shift: float = 0.0       # harmless shift of heat to the superheater
    spray_valve: float = 1.0      # 1 = moves freely, 0 = shut
    oil_pump_a: float = 1.0
    oil_leak: float = 0.0         # % of tank per minute
    oil_warm: float = 0.0         # C on the cooler outlet


@dataclass
class Lineup:
    """What the operator can change."""

    load_target: float = DESIGN_MW
    feed_pump_b: bool = False
    cw_pump_b: bool = False
    ejector_b: bool = False
    oil_pump_b: bool = False
    spray_bypass: bool = False
    drain_isolated: bool = False
    level_source: str = "MEDIAN"
    steam_temp_source: str = "A"


def _clamp(x, lo, hi):
    return lo if x < lo else hi if x > hi else x


def _lag(value, target, tau):
    return value + (target - value) * DT / tau


@dataclass
class Plant:
    faults: Faults = field(default_factory=Faults)
    lineup: Lineup = field(default_factory=Lineup)

    # state
    pressure: float = 14.0
    water_error: float = 0.0       # kg away from the normal drum inventory
    level: float = 0.0
    swell: float = 0.0
    fuel: float = 579.0            # MW fired
    steam_temp: float = 540.0
    spray: float = 5.0
    valve: float = 0.85
    load_ref: float = DESIGN_MW    # ramped set point
    feed_flow: float = 191.0
    tank: float = 60.0             # feed tank %, 100 % = 100 t
    makeup: float = 1.0
    cond_temp: float = 41.5
    air: float = 0.0
    oil_level: float = 70.0
    oil_pressure: float = 1.8
    oil_in: float = 45.0
    ramp: float = 0.1              # MW per second
    bearings: list = field(default_factory=lambda: [80.0, 83.0, 78.0])
    returns: list = field(default_factory=lambda: [62.0, 64.0, 61.0])

    # integrators
    i_fuel: float = 0.0
    i_level: float = 0.0
    i_spray: float = 5.0
    i_makeup: float = 1.0

    def __post_init__(self):
        self.flows = {}
        self.step({"DRUM_LEVEL": 0.0, "STEAM_TEMP": 540.0, "STEAM_FLOW": 190.0})

    def step(self, seen):
        """Advance DT seconds. `seen` is what the controllers read, which may be wrong."""
        f, l = self.faults, self.lineup

        # --- dispatch: load reference ramps to the target
        self.load_ref += _clamp(l.load_target - self.load_ref, -self.ramp * DT, self.ramp * DT)

        # --- turbine: throttle valve holds output
        t_sat, h_f, h_g, rho = steam.drum(self.pressure)
        steam_flow = self.valve * 15.97 * self.pressure
        h_live = H_LIVE + CP_LIVE * (self.steam_temp - 540.0)
        p_cond = steam.condenser_pressure(self.cond_temp)
        h_ext = H_EXTRACT + 0.75 * (h_live - H_LIVE)
        h_exh = steam.exhaust_enthalpy(p_cond) + 0.55 * (h_live - H_LIVE)
        h_cond = CP_WATER * self.cond_temp
        bleed = (H_FEED - h_cond) / (h_ext - h_cond)
        work = (h_live - h_ext) + (1 - bleed) * (h_ext - h_exh)
        power = steam_flow * work / 1000 * GENERATOR_EFF
        self.valve = _clamp(self.valve + 0.00025 * (self.load_ref - power) * DT, 0.2, 1.1)

        # --- firing: fuel holds drum pressure
        err = 14.0 - self.pressure
        self.i_fuel = _clamp(self.i_fuel + 0.15 * err * DT, -150, 150)
        demand = 579.0 * self.load_ref / DESIGN_MW + 150.0 * err + self.i_fuel
        demand = _clamp(demand, 150, 700)
        self.fuel = _lag(self.fuel, demand, 35)
        absorbed = BOILER_EFF * self.fuel * 1000 * (1 - 0.35 * f.late_burn)
        share = SH_SHARE * (1 + 0.15 * (self.fuel / 579 - 1) + f.fuel_shift + 1.1 * f.late_burn)
        q_sh = absorbed * share
        q_evap = absorbed - q_sh

        # --- superheater and spray
        steam_out = steam_flow + f.soot_steam
        drum_steam = steam_out - self.spray
        h_out = (drum_steam * h_g + self.spray * H_FEED + q_sh) / steam_out
        self.steam_temp = _lag(self.steam_temp, 540.0 + (h_out - H_LIVE) / CP_LIVE, 60)
        t_err = seen["STEAM_TEMP"] - 540.0
        want = _clamp(self.i_spray + 0.15 * t_err, 0, 15)
        if 0 < want < 15 or t_err * (want - 7) < 0:
            self.i_spray = _clamp(self.i_spray + 0.0012 * t_err * DT, 0, 15)
        opening = 1.0 if l.spray_bypass else f.spray_valve
        self.spray = _lag(self.spray, want * opening, 15)

        # --- feedwater: three-element control on level and steam flow
        level_err = -seen["DRUM_LEVEL"]
        capacity = (f.feed_pump_a + (1.0 if l.feed_pump_b else 0.0)) * PUMP_CAP
        capacity *= f.suction * _clamp(self.tank / 8.0, 0, 1)
        want_feed = _clamp(seen["STEAM_FLOW"] - self.spray + 0.22 * level_err + self.i_level, 0, 300)
        if want_feed < capacity or level_err < 0:
            self.i_level = _clamp(self.i_level + 0.0010 * level_err * DT, -80, 80)
        self.feed_flow = _lag(self.feed_flow, min(want_feed, capacity), 8)

        # --- drum: mass and energy balance (after Astrom and Bell, 2000, simplified)
        drain = 0.0 if l.drain_isolated else f.drain_leak
        lost = f.tube_leak + drain + 1.0  # 1 kg/s normal blowdown
        d_mass = self.feed_flow - drum_steam - lost
        d_energy = q_evap - self.feed_flow * (h_f - H_FEED) - drum_steam * (h_g - h_f)
        d_pressure = d_energy / DRUM_STORE
        self.pressure = max(8.0, self.pressure + d_pressure * DT)
        self.water_error += d_mass * DT
        self.swell = _lag(self.swell, 650.0 * (drum_steam / 183.0 - 1) - 12000.0 * d_pressure, 12)
        self.level = self.water_error / (rho * DRUM_AREA) * 1000 + self.swell

        # --- feed tank and make-up: every kilogram that leaves the cycle shows up here
        self.i_makeup = _clamp(self.i_makeup + 0.004 * (60 - self.tank) * DT, 0, 15)
        self.makeup = _lag(self.makeup, _clamp(self.i_makeup + 3.0 * (60 - self.tank), 0, 15), 20)
        d_tank = steam_flow + self.makeup - self.feed_flow - self.spray
        self.tank = _clamp(self.tank + d_tank * DT / 1000, 0, 100)

        # --- condenser
        removal = 1.0 + (1.0 if l.ejector_b else 0.0)
        self.air = max(0.0, self.air + (f.air_ingress - removal * min(1.0, self.air + 0.2)) * DT / 240)
        cw = CW_FLOW * min(1.15, f.cw_pump_a + (1.0 if l.cw_pump_b else 0.0))
        cw = max(cw, 0.1 * CW_FLOW)
        rejected = steam_flow * (1 - bleed) * (h_exh - h_cond)  # kW
        rise = rejected / (cw * CP_WATER)
        ntu = CW_NTU * (cw / CW_FLOW) ** -0.4 / (1 + self.air)
        river = 27.0 + f.river_rise
        eff = 1 - 2.718281828 ** -ntu
        self.cond_temp = _lag(self.cond_temp, min(river + rise / eff, 99.0), 60)

        # --- furnace draught and flue gas
        gas = self.fuel / 579.0
        fan_room = 18.0 + 25.0 * (1 - gas)
        furnace = -50.0 + max(0.0, f.tube_leak - fan_room) * 9.0 + 1.0 * f.soot_steam
        flue = 140.0 + 60.0 * (gas - 1) - 0.9 * f.tube_leak + 420.0 * f.late_burn + 60.0 * f.fuel_shift
        oxygen = 3.5 + 6.0 * f.late_burn

        # --- lube oil
        self.oil_level = max(0.0, self.oil_level - f.oil_leak * DT / 60)
        air_in = _clamp(self.oil_level / 20.0, 0.05, 1.0)
        pump = min(1.05, f.oil_pump_a + (1.0 if l.oil_pump_b else 0.0))
        header = 1.8 * pump * air_in * (1 - 0.10 * f.oil_leak)
        self.oil_pressure = _lag(self.oil_pressure, max(header, 0.05), 20)
        self.oil_in = _lag(self.oil_in, 45.0 + f.oil_warm + 0.3 * f.river_rise, 120)
        film = max(self.oil_pressure / 1.8, 0.1)
        for i, (hot, ret) in enumerate(((35.0, 17.0), (38.0, 19.0), (33.0, 16.0))):
            self.bearings[i] = _lag(self.bearings[i], self.oil_in + hot / film, 90)
            self.returns[i] = _lag(self.returns[i], self.oil_in + ret / film, 90)

        self.flows = {
            "power": power, "steam_flow": steam_flow, "steam_out": steam_out,
            "drum_steam": drum_steam, "lost": lost + f.soot_steam, "p_cond": p_cond,
            "h_live": h_live, "h_exh": h_exh, "h_ext": h_ext, "h_cond": h_cond, "bleed": bleed,
            "rejected": rejected / 1000, "work_mw": steam_flow * work / 1000,
            "q_evap": q_evap / 1000, "q_sh": q_sh / 1000, "h_g": h_g, "h_f": h_f,
            "cw_in": river, "cw_out": river + rise, "cw_flow": cw,
            "furnace": furnace, "fan": min(100.0, 100.0 - (fan_room - f.tube_leak) * 1.6), "flue": flue, "oxygen": oxygen,
            "want_spray": want, "want_feed": want_feed, "capacity": capacity,
            "d_mass": d_mass, "d_energy": d_energy, "d_tank": d_tank, "film": film,
        }



_settled = None


def settled_plant():
    """A healthy unit at 200 MW that has run long enough to be steady."""
    global _settled
    if _settled is None:
        plant = Plant()
        for _ in range(3600):
            plant.step({"DRUM_LEVEL": plant.level, "STEAM_TEMP": plant.steam_temp,
                        "STEAM_FLOW": plant.flows["steam_flow"]})
        _settled = plant
    return copy.deepcopy(_settled)
