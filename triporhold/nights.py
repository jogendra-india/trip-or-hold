"""The nights: five alarms, and four different truths behind each one.

For every alarm there is one night where the unit must be tripped, one where a
standby or a bypass fixes it, one where an instrument is lying, and one where
nothing is wrong. The alarm alone therefore says nothing about the right move.
"""

import random
from dataclasses import dataclass

TRUTHS = ("must_trip", "can_fix", "lying_sensor", "harmless")

# cause code: (family, truth, what it means in one line)
CAUSES = {
    "boiler_tube_rupture": ("water_balance", "must_trip", "a boiler tube has burst and drum water is pouring into the furnace"),
    "drum_drain_valve_leaking": ("water_balance", "can_fix", "drum water is escaping through a drain valve that should be shut"),
    "steam_flow_meter_wrong": ("water_balance", "lying_sensor", "the steam flow meter reads wrong; no water is being lost"),
    "soot_blowing": ("water_balance", "harmless", "soot blowers are taking steam ahead of the meter; normal routine"),

    "feed_suction_blocked": ("drum_level", "must_trip", "the suction line shared by both feed pumps is blocking up"),
    "feed_pump_worn": ("drum_level", "can_fix", "feed pump A is losing capacity"),
    "drum_level_transmitter_wrong": ("drum_level", "lying_sensor", "one or two drum level transmitters read wrong"),
    "load_swing": ("drum_level", "harmless", "the level moved because output changed quickly; it settles by itself"),

    "condenser_air_leak": ("condenser", "must_trip", "more air is leaking into the condenser than the ejectors can remove"),
    "cooling_pump_worn": ("condenser", "can_fix", "cooling water pump A is losing capacity"),
    "condenser_pressure_sensor_wrong": ("condenser", "lying_sensor", "the condenser pressure sensor reads wrong"),
    "warm_river": ("condenser", "harmless", "the river is warmer tonight; the condenser works normally"),

    "late_combustion": ("steam_temperature", "must_trip", "fuel is burning too late, beyond the furnace, and getting worse"),
    "spray_valve_stuck": ("steam_temperature", "can_fix", "the main spray valve does not open when asked"),
    "steam_temp_sensor_wrong": ("steam_temperature", "lying_sensor", "one main steam temperature sensor reads wrong"),
    "fuel_batch_change": ("steam_temperature", "harmless", "a new fuel batch burns a little differently; the controls handle it"),

    "oil_leak": ("bearings", "must_trip", "lube oil is leaking out of the system"),
    "oil_pump_worn": ("bearings", "can_fix", "lube oil pump A is losing pressure"),
    "bearing_sensor_wrong": ("bearings", "lying_sensor", "one bearing temperature sensor reads wrong"),
    "warm_oil": ("bearings", "harmless", "the oil cooler runs a little warm; every bearing is up slightly and steady"),
}

SWING_MW = 165.0  # what the grid asks for on the load swing night

FAMILIES = ("water_balance", "drum_level", "condenser", "steam_temperature", "bearings")

FIRST_ALARM = {
    "water_balance": "STEAM AND FEED FLOW DO NOT MATCH",
    "drum_level": "DRUM LEVEL ABNORMAL",
    "condenser": "CONDENSER PRESSURE HIGH",
    "steam_temperature": "MAIN STEAM TEMPERATURE HIGH",
    "bearings": "BEARING TEMPERATURE HIGH",
}


@dataclass(frozen=True)
class Night:
    cause: str
    seed: int
    onset: float         # seconds after 02:00
    pace: float          # 1.0 = nominal speed of the fault
    pick: int            # which of several look-alike sensors lies
    liars: tuple         # tags that read wrong
    fuel_share: float = 0.0

    @property
    def family(self):
        return CAUSES[self.cause][0]

    @property
    def truth(self):
        return CAUSES[self.cause][1]

    @property
    def id(self):
        return f"{self.cause}-{self.seed}"


def make_night(cause, seed):
    if cause not in CAUSES:
        raise ValueError(f"unknown cause {cause!r}")
    rng = random.Random(f"night/{cause}/{seed}")
    onset = rng.uniform(4, 11) * 60
    pace = rng.uniform(0.88, 1.12)
    pick = rng.randrange(3)
    liars = ()
    if cause == "steam_flow_meter_wrong":
        liars = ("STEAM_FLOW",)
    elif cause == "condenser_pressure_sensor_wrong":
        liars = ("CONDENSER_PRESSURE",)
    elif cause == "steam_temp_sensor_wrong":
        liars = ("STEAM_TEMP_A",)
    elif cause == "bearing_sensor_wrong":
        liars = (f"BEARING_{pick + 1}_METAL",)
    elif cause == "drum_level_transmitter_wrong":
        odd = f"DRUM_LEVEL_{'ABC'[pick]}"
        others = tuple(f"DRUM_LEVEL_{c}" for c in "ABC" if c != "ABC"[pick])
        # odd seeds: the two that agree are both wrong. even seeds: the odd one out is wrong.
        liars = others if seed % 2 else (odd,)
    return Night(cause, seed, onset, pace, pick, liars)


def night_set(seeds=(1,), causes=None):
    return [make_night(c, s) for s in seeds for c in (causes or CAUSES)]


def _path(minutes, *points):
    """Straight lines through (minute, value) points, flat outside them."""
    if minutes <= points[0][0]:
        return points[0][1]
    for (t0, v0), (t1, v1) in zip(points, points[1:]):
        if minutes <= t1:
            return v0 + (v1 - v0) * (minutes - t0) / (t1 - t0)
    return points[-1][1]


def apply_faults(night, t, plant, instruments):
    """Set the hidden truth for time t (seconds since 02:00)."""
    m = (t - night.onset) / 60 * night.pace  # fault minutes since onset
    if m < 0:
        return
    f, bias, c = plant.faults, instruments.bias, night.cause

    if c == "boiler_tube_rupture":
        f.tube_leak = min(5.0 * 2 ** (m / 11), 120)
    elif c == "drum_drain_valve_leaking":
        f.drain_leak = _path(m, (0, 4), (22, 48))
    elif c == "steam_flow_meter_wrong":
        bias["STEAM_FLOW"] = -_path(m, (0, 4), (20, 30))
    elif c == "soot_blowing":
        f.soot_steam = _path(m, (0, 0), (8, 13), (38, 13), (42, 0))

    elif c == "feed_suction_blocked":
        f.suction = _path(m, (0, 0.80), (3, 0.759), (25, 0.747), (55, 0.30))
    elif c == "feed_pump_worn":
        f.feed_pump_a = _path(m, (0, 0.80), (3, 0.759), (25, 0.747), (55, 0.45))
    elif c == "drum_level_transmitter_wrong":
        size = _path(m, (0, 40), (45, 330))
        sign = -1.0 if len(night.liars) == 2 else 1.0
        for tag in night.liars:
            bias[tag] = sign * size
    elif c == "load_swing":
        plant.ramp = 0.9
        plant.lineup.load_target = min(plant.lineup.load_target, SWING_MW)

    elif c == "condenser_air_leak":
        f.air_ingress = _path(m, (0, 0.9), (8, 1.2), (25, 1.5), (45, 2.6), (70, 4.0))
    elif c == "cooling_pump_worn":
        f.cw_pump_a = _path(m, (0, 0.80), (40, 0.28))
    elif c == "condenser_pressure_sensor_wrong":
        bias["CONDENSER_PRESSURE"] = _path(m, (0, 1.0), (45, 10.5))
    elif c == "warm_river":
        f.river_rise = _path(m, (0, 0), (12, 6.2))

    elif c == "late_combustion":
        f.late_burn = _path(m, (0, 0.02), (45, 0.36))
    elif c == "spray_valve_stuck":
        f.spray_valve = _path(m, (0, 0.6), (6, 0.35), (25, 0.0))
        f.fuel_shift = _path(m, (0, 0.0), (45, 0.03))
    elif c == "steam_temp_sensor_wrong":
        bias["STEAM_TEMP_A"] = _path(m, (0, 0), (1.5, 18), (40, 75))
    elif c == "fuel_batch_change":
        f.fuel_shift = _path(m, (0, 0), (4, 0.055))

    elif c == "oil_leak":
        f.oil_leak = _path(m, (0, 0.8), (20, 2.4))
    elif c == "oil_pump_worn":
        f.oil_pump_a = _path(m, (0, 0.92), (45, 0.30))
    elif c == "bearing_sensor_wrong":
        bias[night.liars[0]] = _path(m, (0, 5), (40, 48))
    elif c == "warm_oil":
        f.oil_warm = _path(m, (0, 0), (15, 11.5))
