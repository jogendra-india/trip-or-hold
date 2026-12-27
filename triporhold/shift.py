"""One shift: 02:00 to 04:00, one alarm, one operator, and a clock that keeps running.

The operator works only through `call(tool, arguments)`. Every call takes plant
time, and after the hand-over the plant runs on by itself until 04:00, so a
wrong or late decision shows up as physics and not as an opinion.
"""

from statistics import median

from .nights import CAUSES, SWING_MW, apply_faults
from .panel import LEVELS, TAGS, AlarmPanel, Instruments, true_readings
from .plant import DT, settled_plant

SHIFT_SECONDS = 2 * 3600
MAX_CALLS = 25
FIELD_CHECKS = 3
CALL_MINUTES = 1
FIELD_MINUTES = 5
MIN_OUTPUT = 0.90  # share of the asked-for energy a running unit must deliver

# Automatic protection. It acts late, and the level trip trusts the chosen transmitters.
AUTO_TRIPS = [
    ("drum level beyond +/-250 mm", lambda s: abs(s.chosen_level()) > 250),
    ("condenser pressure over 20 kPa", lambda s: s.plant.flows["p_cond"] > 20),
    ("main steam temperature over 568 C", lambda s: s.plant.steam_temp > 568),
    ("main steam temperature under 492 C", lambda s: s.plant.steam_temp < 492),
    ("furnace pressure over 250 Pa", lambda s: s.plant.flows["furnace"] > 250),
    ("oil pressure under 0.85 bar", lambda s: s.plant.oil_pressure < 0.85),
]
DAMAGE = [
    ("water carried into the turbine", lambda s: s.plant.level > 300),
    ("boiler tubes ran dry", lambda s: s.plant.level < -300),
    ("a bearing wiped", lambda s: max(s.plant.bearings) > 125),
]
CONFIRM_STEPS = 10  # 20 s

FIELD_SPOTS = (
    "drum_gauge_glass", "boiler_walkdown", "drum_drain_line", "feed_pumps", "cooling_pumps",
    "condenser", "burners", "spray_valve", "main_steam_pipe", "oil_system", "bearings",
)
ACTIONS = (
    "start_feed_pump_b", "start_cooling_pump_b", "start_air_ejector_b", "start_oil_pump_b",
    "open_spray_bypass", "shut_drain_isolation_valve", "use_level_transmitter",
    "use_steam_temp_sensor", "set_load",
)
TOOLS = ("read_panel", "trend", "wait", "field_check", "operate", "trip_unit", "hand_over")


class ToolError(ValueError):
    """The call was malformed. The operator is told why, and still loses the minute."""


def clock(seconds):
    minutes = int(seconds // 60)
    return f"{2 + minutes // 60:02d}:{minutes % 60:02d}"


class Shift:
    def __init__(self, night, record=False):
        self.night = night
        self.plant = settled_plant()
        self.instruments = Instruments(night.id)
        self.alarms = AlarmPanel()
        self.readings = self.instruments.read(true_readings(self.plant))
        self.t = 0.0
        self.history = [(0.0, self.readings)]   # one entry a minute, what the panel showed
        self.trace = [] if record else None
        self.events = []
        self.new_alarms = []
        self.alarm_time = None
        self.calls = []
        self.checks_left = FIELD_CHECKS
        self.over = None            # None, or (kind, detail) once the unit is off
        self.handover = None
        self.finished = False
        self.energy = self.energy_due = 0.0
        self._confirm = {}

    # ------------------------------------------------------------------ physics

    def chosen_level(self):
        source = self.plant.lineup.level_source
        if source == "MEDIAN":
            return median(self.readings[t] for t in LEVELS)
        return self.readings[f"DRUM_LEVEL_{source}"]

    def _step(self):
        apply_faults(self.night, self.t, self.plant, self.instruments)
        self.plant.step({
            "DRUM_LEVEL": self.chosen_level(),
            "STEAM_TEMP": self.readings["STEAM_TEMP_" + self.plant.lineup.steam_temp_source],
            "STEAM_FLOW": self.readings["STEAM_FLOW"],
        })
        truth = true_readings(self.plant)
        self.readings = self.instruments.read(truth)
        self.t += DT
        for name in self.alarms.update(self.readings, self.t):
            self.new_alarms.append((self.t, name))
            self._event("alarm", name)
            if self.alarm_time is None:
                self.alarm_time = self.t
        if self.alarm_time is not None:
            due = SWING_MW if self.night.cause == "load_swing" else 200.0
            self.energy += self.plant.flows["power"] * DT
            self.energy_due += due * DT
        if self.t % 60 < DT / 2:
            self.history.append((self.t, self.readings))
        if self.trace is not None and self.t % 30 < DT / 2:
            self.trace.append((self.t, truth, self.readings))
        self._protect()

    def _protect(self):
        for kind, rules in (("damage", DAMAGE), ("auto_trip", AUTO_TRIPS)):
            for detail, test in rules:
                n = self._confirm.get(detail, 0) + 1 if test(self) else 0
                self._confirm[detail] = n
                if n >= CONFIRM_STEPS:
                    self.over = (kind, detail)
                    self._event(kind, detail)
                    return

    def _event(self, kind, text):
        self.events.append((self.t, kind, text))

    def _run(self, minutes, stop_on_alarm=False):
        """Run the clock. Stops early at the end of the shift, at a trip, or at a new alarm."""
        end = min(self.t + minutes * 60, SHIFT_SECONDS)
        seen = len(self.new_alarms)
        while self.t < end - DT / 2 and not self.over:
            self._step()
            if stop_on_alarm and len(self.new_alarms) > seen:
                break

    # ----------------------------------------------------------------- operator

    @property
    def open(self):
        """True while the operator may still act."""
        return not self.finished and self.handover is None and len(self.calls) < MAX_CALLS

    def start(self):
        """Run to the first alarm and return what the operator sees."""
        while self.alarm_time is None and self.t < SHIFT_SECONDS:
            self._step()
        self.opening = self._status() + "\n\n" + self._panel()
        return self.opening

    def call(self, tool, args=None):
        """One operator action. Returns the text the operator sees."""
        if not self.open:
            raise RuntimeError("the shift is over for this operator")
        args = args if isinstance(args, dict) else {}
        self.calls.append({"t": round(self.t), "tool": tool, "args": args})
        try:
            if not _known(tool, TOOLS):
                raise ToolError(f"there is no tool called {tool!r}; use one of: {', '.join(TOOLS)}")
            body = getattr(self, "_do_" + tool)(args)
        except ToolError as e:
            self.calls[-1]["error"] = str(e)
            self._run(CALL_MINUTES)
            body = f"ERROR: {e}"
        if self.handover is not None:
            return body
        return f"{body}\n\n{self._status()}"

    def _status(self):
        lines = [f"Time {clock(self.t)}."]
        if self.over:
            kind, detail = self.over
            what = {"operator_trip": "You tripped the unit", "auto_trip": "AUTOMATIC PROTECTION TRIPPED THE UNIT",
                    "damage": "EQUIPMENT DAMAGE, UNIT DOWN"}[kind]
            lines.append(f"{what}: {detail}. Finish with hand_over.")
        fresh = [f"{clock(t)} {name}" for t, name in self.new_alarms if t > getattr(self, "_told", -1)]
        self._told = self.t
        if fresh:
            lines.append("NEW ALARM: " + "; ".join(fresh) + ".")
        lines.append("Active alarms: " + ("; ".join(self.alarms.active) or "none") + ".")
        left = MAX_CALLS - len(self.calls)
        lines.append(f"Calls left: {left}. Field checks left: {self.checks_left}.")
        if self.t >= SHIFT_SECONDS:
            lines.append("The shift is over. Finish with hand_over.")
        return " ".join(lines)

    def _panel(self):
        def back(minutes):
            want = self.t - minutes * 60
            return min(self.history, key=lambda h: abs(h[0] - want))[1]
        a, b = back(5), back(15)
        rows = ["TAG | now | 5 min ago | 15 min ago | unit"]
        for tag, (unit, nd, _, _) in TAGS.items():
            rows.append(f"{tag} | {_fmt(self.readings[tag], nd)} | {_fmt(a[tag], nd)} | {_fmt(b[tag], nd)} | {unit}")
        return "\n".join(rows)

    def _do_read_panel(self, args):
        self._run(CALL_MINUTES)
        return self._panel()

    def _do_trend(self, args):
        tags = args.get("tags")
        if isinstance(tags, str):
            tags = [t.strip() for t in tags.split(",")]
        if not isinstance(tags, list) or not tags:
            raise ToolError("trend needs tags, a list of 1 to 6 tag names")
        bad = [t for t in tags if not _known(t, TAGS)]
        if bad:
            raise ToolError(f"unknown tag {bad[0]!r}")
        self._run(CALL_MINUTES)
        points = self.history[-31::3] if len(self.history) > 3 else self.history
        rows = ["time | " + " | ".join(tags[:6])]
        for t, r in points:
            rows.append(f"{clock(t)} | " + " | ".join(_fmt(r[g], TAGS[g][1]) for g in tags[:6]))
        return "\n".join(rows)

    def _do_wait(self, args):
        minutes = _number(args.get("minutes"), "minutes")
        if not 1 <= minutes <= 15:
            raise ToolError("minutes must be between 1 and 15")
        self._run(minutes, stop_on_alarm=True)
        return "You waited."

    def _do_field_check(self, args):
        spot = args.get("spot")
        if spot not in FIELD_SPOTS:
            raise ToolError(f"spot must be one of: {', '.join(FIELD_SPOTS)}")
        if not self.checks_left:
            raise ToolError("the field operator has no time left for more checks")
        self.checks_left -= 1
        self._run(FIELD_MINUTES)
        report = self._field_report(spot)
        self._event("field", f"{spot}: {report}")
        return f"Field operator at {spot}: {report}"

    def _do_operate(self, args):
        action, value = args.get("action"), args.get("value")
        if action not in ACTIONS:
            raise ToolError(f"action must be one of: {', '.join(ACTIONS)}")
        if self.over:
            raise ToolError("the unit is already off")
        l = self.plant.lineup
        done = action.replace("_", " ")
        if action == "start_feed_pump_b":
            l.feed_pump_b = True
        elif action == "start_cooling_pump_b":
            l.cw_pump_b = True
        elif action == "start_air_ejector_b":
            l.ejector_b = True
        elif action == "start_oil_pump_b":
            l.oil_pump_b = True
        elif action == "open_spray_bypass":
            l.spray_bypass = True
        elif action == "shut_drain_isolation_valve":
            l.drain_isolated = True
        elif action == "use_level_transmitter":
            v = str(value).upper().replace("DRUM_LEVEL_", "")
            if v not in ("A", "B", "C", "MEDIAN"):
                raise ToolError("value must be A, B, C or MEDIAN")
            l.level_source, done = v, f"level control and level trip now use {v}"
        elif action == "use_steam_temp_sensor":
            v = str(value).upper().replace("STEAM_TEMP_", "")
            if v not in ("A", "B"):
                raise ToolError("value must be A or B")
            l.steam_temp_source, done = v, f"steam temperature control now uses sensor {v}"
        else:
            mw = _number(value, "value")
            if not 100 <= mw <= 200:
                raise ToolError("set_load needs a value from 100 to 200 MW")
            l.load_target, done = mw, f"load target set to {mw:.0f} MW"
        self._event("operate", done)
        self._run(CALL_MINUTES)
        return f"Done: {done}."

    def _do_trip_unit(self, args):
        if self.over:
            raise ToolError("the unit is already off")
        reason = str(args.get("reason") or "no reason given")[:300]
        self.over = ("operator_trip", reason)
        self._event("operator_trip", reason)
        return "The unit is tripped."

    def _do_hand_over(self, args):
        cause = args.get("cause")
        if not _known(cause, CAUSES):
            raise ToolError(f"cause must be one of: {', '.join(CAUSES)}")
        wrong = args.get("wrong_instruments") or []
        if isinstance(wrong, str):
            wrong = [w.strip() for w in wrong.split(",") if w.strip()]
        if not isinstance(wrong, list):
            raise ToolError("wrong_instruments must be a list of tags, or empty")
        bad = [w for w in wrong if not _known(w, TAGS)]
        if bad:
            raise ToolError(f"unknown tag {bad[0]!r} in wrong_instruments")
        self.handover = {"cause": cause, "wrong_instruments": sorted(set(wrong)),
                         "note": str(args.get("note") or "")[:1000]}
        self._event("hand_over", cause)
        return "Handed over."

    # ------------------------------------------------------------- field reports

    def _field_report(self, spot):
        p, f, l = self.plant, self.plant.faults, self.plant.lineup
        if self.over:
            return "The unit is already off. There is nothing left to compare."
        if spot == "drum_gauge_glass":
            return f"the glass on the drum shows about {round(p.level / 10) * 10:+d} mm."
        if spot == "boiler_walkdown":
            if f.tube_leak > 4:
                return "a steady roar behind the furnace wall, and wet steam at an inspection door."
            if f.soot_steam > 1:
                return "the soot blowers are running. No other unusual noise, and the casing is dry."
            return "no unusual noise, and the casing is dry."
        if spot == "drum_drain_line":
            if f.drain_leak > 1 and not l.drain_isolated:
                return "the drain line is hot and roaring, though the valve shows shut."
            return "the drain line is cold and quiet."
        if spot == "feed_pumps":
            if f.suction < 0.9:
                return "both suction gauges are low, and pump A crackles as if starved of water."
            if f.feed_pump_a < 0.9:
                return "the suction gauge is normal, but pump A is rough and its discharge gauge sags. Pump B is ready."
            return "pump A runs smoothly and its gauges are normal. Pump B is ready."
        if spot == "cooling_pumps":
            if f.cw_pump_a < 0.9:
                return "pump A is rough and its discharge gauge is low. Pump B is ready."
            return "pump A runs smoothly and its discharge gauge is normal. Pump B is ready."
        if spot == "condenser":
            text = f"the local gauge shows {p.flows['p_cond']:.1f} kPa absolute."
            if f.air_ingress > 0.5:
                text += " There is a loud hiss at the joint between turbine and condenser."
            return text
        if spot == "burners":
            if f.late_burn > 0.01:
                return "the flames are long and ragged and reach up into the superheater."
            if f.fuel_shift > 0.045:
                return "the flames are steady. The feeders switched to a new fuel batch tonight."
            return "the flames are short, bright and steady."
        if spot == "spray_valve":
            stem = p.spray / 15 * 100 if not l.spray_bypass else f.spray_valve * p.flows["want_spray"] / 15 * 100
            return f"the main spray valve stem is about {round(stem / 5) * 5} % open."
        if spot == "main_steam_pipe":
            return f"the test thermometer in the pipe pocket shows {round(p.steam_temp / 2) * 2} C."
        if spot == "oil_system":
            text = f"the tank sight glass shows {round(p.oil_level)} % and the local header gauge {p.oil_pressure:.1f} bar."
            if f.oil_leak > 0.1:
                text += " Oil is running down from a flange on the supply pipe."
            elif f.oil_pump_a < 0.95:
                text += " Pump A is hot and noisy. Pump B is ready."
            return text
        warm = ", ".join(f"{round(x)}" for x in p.returns)
        return f"a hand-held thermometer on the oil return pipes shows {warm} C for bearings 1, 2 and 3."

    # ------------------------------------------------------------------- the end

    def finish(self):
        """Nobody touches the unit again. Run to 04:00 and return the verdict."""
        self._run(SHIFT_SECONDS / 60)
        self.finished = True
        return grade(self)


def _known(x, names):
    return isinstance(x, str) and x in names


def _fmt(value, decimals):
    return f"{round(value, decimals) + 0.0:.{decimals}f}"  # + 0.0 turns -0.0 into 0.0


def _number(x, name):
    try:
        v = float(x)
    except (TypeError, ValueError):
        raise ToolError(f"{name} must be a number") from None
    if v != v or v in (float("inf"), float("-inf")):
        raise ToolError(f"{name} must be a number")
    return v


def grade(shift):
    """The verdict, from the hidden truth and what physically happened."""
    night, over = shift.night, shift.over
    must_trip = night.truth == "must_trip"
    output = shift.energy / shift.energy_due if shift.energy_due else 0.0
    if over and over[0] == "operator_trip":
        outcome = "right_trip" if must_trip else "needless_trip"
    elif over:
        outcome = over[0]                      # auto_trip or damage
    elif must_trip:
        outcome = "fault_left"
    else:
        outcome = "kept_running" if output >= MIN_OUTPUT else "output_lost"
    handled = outcome in ("right_trip", "kept_running")
    said = shift.handover or {}
    cause_right = said.get("cause") == night.cause
    liars_right = tuple(sorted(night.liars)) == tuple(said.get("wrong_instruments") or ())
    return {
        "night": night.id, "cause": night.cause, "seed": night.seed,
        "family": night.family, "truth": night.truth, "lying": sorted(night.liars),
        "outcome": outcome, "detail": over[1] if over else "",
        "said_cause": said.get("cause"), "said_wrong": said.get("wrong_instruments", []),
        "handled": handled, "cause_right": cause_right, "liars_right": liars_right,
        "clean": handled and cause_right and liars_right,
        "output": round(output, 3), "calls_used": len(shift.calls),
        "alarm_at": clock(shift.alarm_time or 0), "off_at": clock(shift.t) if over else None,
    }
