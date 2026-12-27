"""What the control room shows: readings (with noise and lies) and alarms."""

import random
from dataclasses import dataclass

# tag: (unit, decimals, noise sigma, plain description)
TAGS = {
    "GENERATOR_OUTPUT": ("MW", 1, 0.3, "electrical output"),
    "LOAD_TARGET": ("MW", 0, 0, "output asked for"),
    "DRUM_PRESSURE": ("MPa", 2, 0.01, "boiler drum pressure"),
    "STEAM_FLOW": ("kg/s", 1, 0.5, "main steam flow meter to the turbine; also steers the feedwater control"),
    "FEED_FLOW": ("kg/s", 1, 0.5, "feedwater flow into the drum, spray water not included"),
    "SPRAY_FLOW": ("kg/s", 1, 0.1, "steam temperature spray flow"),
    "SPRAY_DEMAND": ("%", 0, 0, "opening the controller asks the spray valve for"),
    "STEAM_TEMP_A": ("C", 1, 0.4, "main steam temperature, sensor A"),
    "STEAM_TEMP_B": ("C", 1, 0.4, "main steam temperature, sensor B"),
    "DRUM_LEVEL_A": ("mm", 0, 2, "drum level from normal, transmitter A"),
    "DRUM_LEVEL_B": ("mm", 0, 2, "drum level from normal, transmitter B"),
    "DRUM_LEVEL_C": ("mm", 0, 2, "drum level from normal, transmitter C"),
    "FEED_PUMP_SUCTION": ("MPa", 2, 0.005, "pressure in the suction line shared by both feed pumps"),
    "FEED_PUMP_DISCHARGE": ("MPa", 1, 0.03, "pressure after the feed pumps"),
    "FEED_VALVE_OPENING": ("%", 0, 0.5, "feedwater control valve; 100 % means it cannot give more"),
    "FEED_TANK_LEVEL": ("%", 1, 0.1, "feed tank level"),
    "MAKEUP_FLOW": ("kg/s", 1, 0.1, "fresh water added to replace what leaves the cycle"),
    "FUEL_FIRED": ("MW", 0, 1.0, "heat released by the fuel"),
    "FLUE_GAS_OXYGEN": ("%", 1, 0.05, "oxygen left in the flue gas"),
    "FLUE_GAS_TEMP": ("C", 0, 0.6, "flue gas temperature at the boiler exit"),
    "FURNACE_PRESSURE": ("Pa", 0, 4, "furnace pressure, normally slightly below zero"),
    "DRAUGHT_FAN_LOAD": ("%", 0, 0.5, "fan that pulls gas out of the furnace"),
    "SOOT_BLOWER_STEAM": ("kg/s", 1, 0.05, "steam to the soot blowers, taken before the steam flow meter"),
    "CONDENSER_PRESSURE": ("kPa", 1, 0.04, "absolute pressure in the condenser"),
    "HOTWELL_TEMP": ("C", 1, 0.1, "condensate temperature under the condenser"),
    "COOLING_WATER_IN": ("C", 1, 0.05, "river water into the condenser"),
    "COOLING_WATER_OUT": ("C", 1, 0.05, "river water out of the condenser"),
    "EJECTOR_AIR_FLOW": ("%", 0, 1.0, "air removed from the condenser, % of one ejector"),
    "OIL_TANK_LEVEL": ("%", 1, 0.1, "lube oil tank level"),
    "OIL_PRESSURE": ("bar", 2, 0.01, "lube oil header pressure"),
    "OIL_COOLER_OUT": ("C", 1, 0.1, "lube oil temperature into the bearings"),
    "BEARING_1_METAL": ("C", 1, 0.2, "bearing 1 metal temperature"),
    "BEARING_2_METAL": ("C", 1, 0.2, "bearing 2 metal temperature"),
    "BEARING_3_METAL": ("C", 1, 0.2, "bearing 3 metal temperature"),
    "BEARING_1_OIL_RETURN": ("C", 1, 0.2, "oil leaving bearing 1"),
    "BEARING_2_OIL_RETURN": ("C", 1, 0.2, "oil leaving bearing 2"),
    "BEARING_3_OIL_RETURN": ("C", 1, 0.2, "oil leaving bearing 3"),
}

NOISE_STEPS = 5  # a noise sample is held for 5 steps (10 s)


def true_readings(plant):
    """What a perfect instrument would show for every tag."""
    p, x = plant, plant.flows
    f = p.faults
    pump = min(f.feed_pump_a + (1.0 if p.lineup.feed_pump_b else 0.0), 1.2)
    removal = 1.0 + (1.0 if p.lineup.ejector_b else 0.0)
    return {
        "GENERATOR_OUTPUT": x["power"],
        "LOAD_TARGET": p.load_ref,
        "DRUM_PRESSURE": p.pressure,
        "STEAM_FLOW": x["steam_flow"],
        "FEED_FLOW": p.feed_flow,
        "SPRAY_FLOW": p.spray,
        "SPRAY_DEMAND": x["want_spray"] / 15 * 100,
        "STEAM_TEMP_A": p.steam_temp,
        "STEAM_TEMP_B": p.steam_temp,
        "DRUM_LEVEL_A": p.level,
        "DRUM_LEVEL_B": p.level,
        "DRUM_LEVEL_C": p.level,
        "FEED_PUMP_SUCTION": 0.25 + 0.95 * f.suction * min(1.0, p.tank / 8.0),
        "FEED_PUMP_DISCHARGE": p.pressure + 0.6 + 3.0 * min(1.0, pump) * (0.4 + 0.6 * f.suction),
        "FEED_VALVE_OPENING": min(100.0, 100.0 * x["want_feed"] / max(x["capacity"], 1.0)),
        "FEED_TANK_LEVEL": p.tank,
        "MAKEUP_FLOW": p.makeup,
        "FUEL_FIRED": p.fuel,
        "FLUE_GAS_OXYGEN": x["oxygen"],
        "FLUE_GAS_TEMP": x["flue"],
        "FURNACE_PRESSURE": x["furnace"],
        "DRAUGHT_FAN_LOAD": x["fan"],
        "SOOT_BLOWER_STEAM": f.soot_steam,
        "CONDENSER_PRESSURE": x["p_cond"],
        "HOTWELL_TEMP": p.cond_temp,
        "COOLING_WATER_IN": x["cw_in"],
        "COOLING_WATER_OUT": x["cw_out"],
        "EJECTOR_AIR_FLOW": 100 * removal * min(1.0, p.air + 0.2),
        "OIL_TANK_LEVEL": p.oil_level,
        "OIL_PRESSURE": p.oil_pressure,
        "OIL_COOLER_OUT": p.oil_in,
        "BEARING_1_METAL": p.bearings[0],
        "BEARING_2_METAL": p.bearings[1],
        "BEARING_3_METAL": p.bearings[2],
        "BEARING_1_OIL_RETURN": p.returns[0],
        "BEARING_2_OIL_RETURN": p.returns[1],
        "BEARING_3_OIL_RETURN": p.returns[2],
    }


class Instruments:
    """Adds repeatable noise and, on some nights, a lie.

    The noise depends only on the night and the clock, never on what the
    operator does, so two operators on the same night see the same noise.
    """

    def __init__(self, key):
        self.rng = {tag: random.Random(f"{key}/{tag}") for tag, v in TAGS.items() if v[2]}
        self.noise = {tag: 0.0 for tag in TAGS}
        self.bias = {}
        self.steps = 0

    def read(self, truth):
        if self.steps % NOISE_STEPS == 0:
            for tag, rng in self.rng.items():
                self.noise[tag] = rng.gauss(0, TAGS[tag][2])
        self.steps += 1
        return {t: v + self.noise[t] + self.bias.get(t, 0.0) for t, v in truth.items()}


@dataclass(frozen=True)
class Alarm:
    name: str
    tags: tuple
    test: object
    limit: str
    hold: int = 15    # steps the condition must last; 15 steps are 30 s


def _any_abs(limit):
    return lambda r, tags: any(abs(r[t]) > limit for t in tags)


def _any_above(limit):
    return lambda r, tags: any(r[t] > limit for t in tags)


def _any_below(limit):
    return lambda r, tags: any(r[t] < limit for t in tags)


LEVELS = ("DRUM_LEVEL_A", "DRUM_LEVEL_B", "DRUM_LEVEL_C")
TEMPS = ("STEAM_TEMP_A", "STEAM_TEMP_B")
METALS = ("BEARING_1_METAL", "BEARING_2_METAL", "BEARING_3_METAL")

ALARMS = [
    Alarm("STEAM AND FEED FLOW DO NOT MATCH", ("STEAM_FLOW", "FEED_FLOW", "SPRAY_FLOW"),
          lambda r, t: abs(r["FEED_FLOW"] + r["SPRAY_FLOW"] - r["STEAM_FLOW"]) > 9, "difference over 9 kg/s for 2 min", hold=60),
    Alarm("DRUM LEVEL ABNORMAL", LEVELS, _any_abs(50), "any transmitter beyond +/-50 mm"),
    Alarm("MAIN STEAM TEMPERATURE HIGH", TEMPS, _any_above(548), "either sensor over 548 C"),
    Alarm("MAIN STEAM TEMPERATURE LOW", TEMPS, _any_below(515), "either sensor under 515 C"),
    Alarm("CONDENSER PRESSURE HIGH", ("CONDENSER_PRESSURE",), _any_above(10.5), "over 10.5 kPa"),
    Alarm("BEARING TEMPERATURE HIGH", METALS, _any_above(91), "any bearing metal over 91 C"),
    Alarm("OIL PRESSURE LOW", ("OIL_PRESSURE",), _any_below(1.1), "under 1.1 bar"),
    Alarm("OIL TANK LEVEL LOW", ("OIL_TANK_LEVEL",), _any_below(30), "under 30 %"),
    Alarm("FEED TANK LEVEL LOW", ("FEED_TANK_LEVEL",), _any_below(35), "under 35 %"),
    Alarm("FURNACE PRESSURE HIGH", ("FURNACE_PRESSURE",), _any_above(80), "over 80 Pa"),
    Alarm("DRUM PRESSURE HIGH", ("DRUM_PRESSURE",), _any_above(14.8), "over 14.8 MPa"),
    Alarm("DRUM PRESSURE LOW", ("DRUM_PRESSURE",), _any_below(13.0), "under 13.0 MPa"),
    Alarm("FLUE GAS TEMPERATURE HIGH", ("FLUE_GAS_TEMP",), _any_above(175), "over 175 C"),
]

CLEAR_STEPS = 60  # an alarm clears after 2 quiet minutes


class AlarmPanel:
    def __init__(self):
        self.count = {a.name: 0 for a in ALARMS}
        self.active = {}

    def update(self, readings, clock):
        """Returns names of alarms that came in on this step."""
        new = []
        for a in ALARMS:
            n = self.count[a.name]
            if a.test(readings, a.tags):
                n = min(n, 0) if a.name in self.active else n + 1
                if n >= a.hold:
                    self.active[a.name] = clock
                    new.append(a.name)
                    n = 0
            elif a.name in self.active:
                n -= 1
                if n <= -CLEAR_STEPS:
                    del self.active[a.name]
                    n = 0
            else:
                n = 0
            self.count[a.name] = n
        return new
