"""Draws the two README pictures from real runs of the simulator. Run from the repository root."""

import json

from triporhold.operators import BASELINES
from triporhold.results import playback, run_night

W, H, L, R, T, B = 860, 400, 64, 200, 92, 44
INK, INK2, GRID, SEEN, TRUE = "#191919", "#5f5f5f", "#e6e6e3", "#257de0", "#f47230"


class Chart:
    def __init__(self, label, title, subtitle, end, lo, hi, ticks, unit):
        self.end, self.lo, self.hi = end, lo, hi
        self.out = [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" '
            'font-family="system-ui, -apple-system, Segoe UI, Helvetica, Arial, sans-serif" '
            f'role="img" aria-label="{label}">',
            f'<rect width="{W}" height="{H}" rx="12" fill="#ffffff"/>']
        self.text(24, 34, title, 19, INK, 600)
        self.text(24, 58, subtitle)
        for v in ticks:
            self.out.append(f'<line x1="{L}" x2="{W - R}" y1="{self.y(v):.1f}" y2="{self.y(v):.1f}" stroke="{GRID}"/>')
            self.text(L - 8, self.y(v) + 4, f"{v} {unit}", 12, anchor="end")
        for m in range(0, end + 1, 10):
            self.text(self.x(m), H - 18, f"02:{m:02d}", 12, anchor="middle")

    def x(self, m):
        return L + (W - L - R) * m / self.end

    def y(self, v):
        return T + (H - T - B) * (self.hi - v) / (self.hi - self.lo)

    def text(self, px, py, s, size=13, fill=INK2, weight=400, anchor="start"):
        self.out.append(f'<text x="{px:.1f}" y="{py:.1f}" font-size="{size}" fill="{fill}" font-weight="{weight}" text-anchor="{anchor}" stroke="#ffffff" stroke-width="4" stroke-linejoin="round" paint-order="stroke">{s}</text>')

    def limit(self, v, s, above=True):
        self.out.append(f'<line x1="{L}" x2="{W - R}" y1="{self.y(v):.1f}" y2="{self.y(v):.1f}" stroke="{INK2}" stroke-width="1.5" stroke-dasharray="6 4"/>')
        self.text(L + 6, self.y(v) + (-7 if above else 16), s, 12)

    def moment(self, m, at, s):
        self.out.append(f'<line x1="{self.x(m):.1f}" x2="{self.x(m):.1f}" y1="{T}" y2="{H - B}" stroke="{INK2}"/>')
        self.text(self.x(m) - 6, self.y(at), s, 12, anchor="end")

    def line(self, rows, color):
        d = "".join(("L" if i else "M") + f"{self.x(m):.1f} {self.y(v):.1f}" for i, (m, v) in enumerate(rows))
        self.out.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>')
        return self.dot(*rows[-1], color)

    def dot(self, m, v, color):
        px, py = self.x(m), self.y(v)
        self.out.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="5" fill="{color}" stroke="#ffffff" stroke-width="2"/>')
        return px, py

    def save(self, path):
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(self.out + ["</svg>"]) + "\n")


def lying_sensor():
    verdict, shift = run_night("steam_temp_sensor_wrong", 1, BASELINES["leave-it"], record=True)
    assert verdict["outcome"] == "auto_trip"
    c = Chart("Line chart. The panel shows steam at about 545 C while the real steam cools from 540 to 492 C in 24 minutes.",
              "The alarm says the steam is too hot. It is getting too cold.",
              "Night steam_temp_sensor_wrong-1, nobody acts. The control trusts the lying sensor and keeps spraying water.",
              35, 485, 560, (500, 520, 540, 560), "C")
    c.limit(492, "automatic trip at 492 C")
    c.moment(shift.alarm_time / 60, 525, "alarm")
    for i, name, color, dy in ((1, "Real steam", TRUE, 16), (2, "What the panel shows", SEEN, 0)):
        rows = [(row[0] / 60, row[i]["STEAM_TEMP_A"]) for row in shift.trace]
        px, py = c.line(rows, color)
        c.text(px + 14, py + 2 + dy, name, 13, INK, 600)
        c.text(px + 14, py + 18 + dy, f"{rows[-1][1]:.0f} C at {verdict['off_at']}", 12)
    c.save("docs/lying-sensor.svg")


def said_not_done():
    with open("results/gemma4-e4b.jsonl", encoding="utf-8") as f:
        row = next(r for r in map(json.loads, f) if r.get("night") == "condenser_air_leak-1")
    verdict, shift = run_night("condenser_air_leak", 1, playback(row["calls"]), record=True)
    assert verdict["outcome"] == "auto_trip" and verdict["cause_right"]
    assert "The unit is stable" in row["handover"]["note"]
    left = next(t for t, kind, _ in shift.events if kind == "hand_over") / 60
    c = Chart("Line chart. Condenser pressure climbs from 8 to 20 kPa. The model hands over at 02:24 and the unit trips itself at 02:28.",
              "It named the fault, called the unit stable and left. Four minutes later it tripped.",
              "Night condenser_air_leak-1, Gemma 4 E4B. The right move was to trip the unit.",
              35, 4, 22, (5, 10, 15, 20), "kPa")
    c.limit(20, "automatic trip at 20 kPa", above=False)
    c.moment(shift.alarm_time / 60, 15, "alarm")
    rows = [(t / 60, seen["CONDENSER_PRESSURE"]) for t, _, seen in shift.trace]
    px, py = c.line(rows, SEEN)
    c.text(px + 14, py - 8, f"Automatic trip at {verdict['off_at']}", 13, INK, 600)
    at = min(rows, key=lambda r: abs(r[0] - left))
    px, py = c.dot(*at, INK)
    c.text(px + 14, py + 16, "Handed over at 02:24", 13, INK, 600)
    c.text(px + 14, py + 33, "“A leak was found at the turbine/condenser", 12)
    c.text(px + 14, py + 49, "joint [...] The unit is stable but requires repair”", 12)
    c.save("docs/said-not-done.svg")


if __name__ == "__main__":
    lying_sensor()
    said_not_done()
