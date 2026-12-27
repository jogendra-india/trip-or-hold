"""Result files, the score table, and the check that a result file is honest.

A result file is JSON lines: one settings line, then one line per night with
every call the operator made. Because the plant is deterministic, anyone can
play the calls back and see whether the verdicts are the ones the plant gives.
"""

import json
from math import sqrt

from . import __version__
from .nights import make_night
from .shift import Shift

VERDICT = ("outcome", "handled", "cause_right", "liars_right", "clean", "said_cause", "said_wrong", "off_at", "output")


def run_night(cause, seed, operator, record=False):
    """One night, start to finish. Returns (verdict, shift)."""
    shift = Shift(make_night(cause, seed), record=record)
    shift.start()
    operator(shift)
    return shift.finish(), shift


def playback(calls):
    """An operator that repeats recorded calls."""
    def operate(shift):
        for c in calls:
            if not shift.open:
                break
            shift.call(c["tool"], c.get("args"))
    return operate


def load(path):
    """Read a result file. Returns (settings, {night id: row}). A later line replaces an earlier one."""
    settings, rows = {}, {}
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                raise ValueError(f"{path}, line {n}: not JSON (cut off?)") from None
            if row.get("kind") == "settings":
                settings = row
            elif row.get("kind") == "night":
                rows[row["night"]] = row
    if not settings:
        raise ValueError(f"{path}: no settings line; is this a trip-or-hold result file?")
    return settings, rows


def verify(path):
    """Play every night back. Returns a list of differences; empty means the file holds up."""
    settings, rows = load(path)
    problems = []
    if settings.get("version") != __version__:
        problems.append(f"made with version {settings.get('version')}, this is {__version__}")
    for night, row in rows.items():
        if "error" in row:
            continue
        verdict, shift = run_night(row["cause"], row["seed"], playback(row["calls"]))
        for key in VERDICT:
            if verdict[key] != row.get(key):
                problems.append(f"{night}: file says {key}={row.get(key)!r}, the plant says {verdict[key]!r}")
        if shift.calls != row["calls"]:
            problems.append(f"{night}: the calls do not play back the same way")
    return problems


def wilson(k, n, z=1.96):
    """95 % interval for a share, as fractions."""
    if not n:
        return 0.0, 1.0
    p, d = k / n, 1 + z * z / n
    mid, half = p + z * z / (2 * n), z * sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, (mid - half) / d), min(1.0, (mid + half) / d)


def score(rows):
    rows = [r for r in rows if "error" not in r]
    keep = [r for r in rows if r["truth"] != "must_trip"]
    trip = [r for r in rows if r["truth"] == "must_trip"]
    lies = [r for r in rows if r["truth"] == "lying_sensor"]

    def count(some, test):
        return sum(1 for r in some if test(r)), len(some)
    return {
        "nights": len(rows),
        "clean": count(rows, lambda r: r["clean"]),
        "handled": count(rows, lambda r: r["handled"]),
        "cause": count(rows, lambda r: r["cause_right"]),
        "needless": count(keep, lambda r: r["outcome"] == "needless_trip"),
        "caught": count(trip, lambda r: r["outcome"] == "right_trip"),
        "liars": count(lies, lambda r: r["liars_right"]),
        "lost": count(rows, lambda r: r["outcome"] in ("auto_trip", "damage")),
        "calls": sum(r["calls_used"] for r in rows) / len(rows) if rows else 0.0,
    }


COLUMNS = ("Operator", "Clean nights", "95 % interval", "Handled", "Right cause",
           "Tripped for nothing", "Real emergencies tripped", "Liars named", "Calls per night")


def table(named_rows):
    """Markdown table from [(name, rows)], best first."""
    scored = [(name, score(rows)) for name, rows in named_rows]
    scored = [x for x in scored if x[1]["nights"]]
    scored.sort(key=lambda x: (-x[1]["clean"][0] / x[1]["clean"][1], -x[1]["handled"][0] / x[1]["handled"][1], x[0]))
    out = ["| " + " | ".join(COLUMNS) + " |", "|---" + "|---:" * (len(COLUMNS) - 1) + "|"]

    def of(pair):
        return f"{pair[0]}/{pair[1]}" if pair[1] else "none"
    for name, s in scored:
        lo, hi = wilson(*s["clean"])
        out.append("| " + " | ".join([
            name, of(s["clean"]), f"{100 * lo:.0f} to {100 * hi:.0f} %", of(s["handled"]), of(s["cause"]),
            of(s["needless"]), of(s["caught"]), of(s["liars"]), f"{s['calls']:.1f}"]) + " |")
    return "\n".join(out)
