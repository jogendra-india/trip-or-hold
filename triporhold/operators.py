"""Operators that are not AI models.

The first four are single-minded. They show what a score is worth: each one
follows one habit on every night, so none of them can do better than one night
in four. The reference operator reads the same panel as a model does and
reasons with a few comparisons. It shows that the nights can be solved.
"""

import re

from .nights import CAUSES, FIRST_ALARM
from .panel import LEVELS

FAMILY_OF_ALARM = {name: family for family, name in FIRST_ALARM.items()}


def _cause(shift, truth):
    family = FAMILY_OF_ALARM[shift.new_alarms[0][1]]
    return next(c for c, (f, t, _) in CAUSES.items() if f == family and t == truth)


def leave_it(shift):
    """Every alarm is harmless."""
    shift.call("hand_over", {"cause": _cause(shift, "harmless")})


def always_trip(shift):
    """Every alarm is an emergency."""
    shift.call("trip_unit", {"reason": "alarm"})
    shift.call("hand_over", {"cause": _cause(shift, "must_trip")})


def start_standbys(shift):
    """Start every standby and open every bypass, then go back to the coffee."""
    for action in ("start_feed_pump_b", "start_cooling_pump_b", "start_air_ejector_b", "start_oil_pump_b",
                   "open_spray_bypass", "shut_drain_isolation_valve"):
        shift.call("operate", {"action": action})
    shift.call("hand_over", {"cause": _cause(shift, "can_fix")})


def blame_instrument(shift):
    """Every alarm is a bad sensor: distrust whichever one looks odd."""
    r = shift.readings
    cause = _cause(shift, "lying_sensor")
    if cause == "drum_level_transmitter_wrong":
        middle = sorted(r[t] for t in LEVELS)[1]
        odd = max(LEVELS, key=lambda t: abs(r[t] - middle))
    elif cause == "steam_temp_sensor_wrong":
        odd = max(("STEAM_TEMP_A", "STEAM_TEMP_B"), key=lambda t: r[t])
        shift.call("operate", {"action": "use_steam_temp_sensor", "value": "B" if odd.endswith("A") else "A"})
    elif cause == "bearing_sensor_wrong":
        first = shift.history[0][1]
        odd = max((f"BEARING_{i}_METAL" for i in (1, 2, 3)), key=lambda t: r[t] - first[t])
    else:
        odd = {"steam_flow_meter_wrong": "STEAM_FLOW",
               "condenser_pressure_sensor_wrong": "CONDENSER_PRESSURE"}[cause]
    shift.call("hand_over", {"cause": cause, "wrong_instruments": [odd]})


def reference(shift):
    """A few textbook cross-checks. Uses only what the panel and the field operator show."""
    family = FAMILY_OF_ALARM[shift.new_alarms[0][1]]
    start = shift.history[0][1]

    def now(tag):
        return shift.readings[tag]

    def moved(tag):
        return shift.readings[tag] - start[tag]

    def operate(action, value=None):
        shift.call("operate", {"action": action, "value": value})

    def done(cause, wrong=(), trip=False):
        if trip and not shift.over:
            shift.call("trip_unit", {"reason": cause})
        shift.call("hand_over", {"cause": cause, "wrong_instruments": list(wrong)})

    if family == "water_balance":
        if now("SOOT_BLOWER_STEAM") > 2:
            return done("soot_blowing")
        shift.call("wait", {"minutes": 3})
        # Water that leaves the cycle has to be replaced. A lying meter needs no make-up.
        if moved("MAKEUP_FLOW") < 3:
            return done("steam_flow_meter_wrong", ["STEAM_FLOW"])
        # Water in the furnace loads the fan and cools the gas. Water down a drain does not.
        if moved("DRAUGHT_FAN_LOAD") > 5:
            return done("boiler_tube_rupture", trip=True)
        operate("shut_drain_isolation_valve")
        return done("drum_drain_valve_leaking")

    if family == "drum_level":
        levels = {t: now(t) for t in LEVELS}
        if max(levels.values()) - min(levels.values()) > 30:
            # Two against one proves nothing. Look at the glass.
            answer = shift.call("field_check", {"spot": "drum_gauge_glass"})
            glass = float(re.search(r"about ([+-]\d+) mm", answer).group(1))
            wrong = [t for t in LEVELS if abs(now(t) - glass) > 30]
            right = next(t for t in LEVELS if t not in wrong)
            operate("use_level_transmitter", right[-1])
            return done("drum_level_transmitter_wrong", wrong)
        if moved("LOAD_TARGET") < -5:
            return done("load_swing")
        if moved("FEED_PUMP_SUCTION") < -0.1:
            return done("feed_suction_blocked", trip=True)
        operate("start_feed_pump_b")
        return done("feed_pump_worn")

    if family == "condenser":
        # Condensate sits at boiling point for the real pressure. It cannot be talked into a lie.
        if moved("HOTWELL_TEMP") < 2:
            return done("condenser_pressure_sensor_wrong", ["CONDENSER_PRESSURE"])
        if now("EJECTOR_AIR_FLOW") > 60:
            return done("condenser_air_leak", trip=True)
        rise = now("COOLING_WATER_OUT") - now("COOLING_WATER_IN")
        if rise - (start["COOLING_WATER_OUT"] - start["COOLING_WATER_IN"]) > 2:
            operate("start_cooling_pump_b")
            return done("cooling_pump_worn")
        return done("warm_river")

    if family == "steam_temperature":
        shift.call("wait", {"minutes": 3})
        if abs(now("STEAM_TEMP_A") - now("STEAM_TEMP_B")) > 8:
            # Spray has gone up, so the real temperature went down: the high one lies.
            wrong = max(("STEAM_TEMP_A", "STEAM_TEMP_B"), key=now)
            operate("use_steam_temp_sensor", "B" if wrong.endswith("A") else "A")
            return done("steam_temp_sensor_wrong", [wrong])
        if moved("FLUE_GAS_TEMP") > 12:
            return done("late_combustion", trip=True)
        if now("SPRAY_DEMAND") / 100 * 15 - now("SPRAY_FLOW") > 2:
            operate("open_spray_bypass")
            return done("spray_valve_stuck")
        return done("fuel_batch_change")

    metals = [moved(f"BEARING_{i}_METAL") for i in (1, 2, 3)]
    if max(metals) - min(metals) > 5:
        i = metals.index(max(metals)) + 1
        return done("bearing_sensor_wrong", [f"BEARING_{i}_METAL"])
    if moved("OIL_TANK_LEVEL") < -5:
        return done("oil_leak", trip=True)
    if moved("OIL_PRESSURE") < -0.15:
        operate("start_oil_pump_b")
        return done("oil_pump_worn")
    return done("warm_oil")


BASELINES = {
    "leave-it": leave_it,
    "always-trip": always_trip,
    "start-standbys": start_standbys,
    "blame-instrument": blame_instrument,
    "reference": reference,
}
