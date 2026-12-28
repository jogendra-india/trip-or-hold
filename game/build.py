"""Builds the browser game: one page with nothing to download and no server.

    python game/build.py

writes docs/index.html from the files in this folder, the constants of the Python
simulator and the recorded nights in results/. tests/test_game.py fails when the page is stale.
"""

import base64
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

from triporhold import __version__, nights, panel, plant, shift, steam  # noqa: E402
from triporhold.results import load  # noqa: E402

PAGE = ROOT / "docs" / "index.html"
PLANT_NUMBERS = ("DT", "DESIGN_MW", "H_LIVE", "CP_LIVE", "H_FEED", "H_EXTRACT", "BOILER_EFF", "GENERATOR_EFF",
                 "SH_SHARE", "DRUM_STORE", "DRUM_AREA", "CW_FLOW", "CW_NTU", "CP_WATER", "PUMP_CAP")
FONTS = (("barlow-latin-400-normal.woff2", "Barlow", 400), ("barlow-latin-600-normal.woff2", "Barlow", 600),
         ("barlow-condensed-latin-600-normal.woff2", "Barlow Condensed", 600))
LIMITS = ("SHIFT_SECONDS", "MAX_CALLS", "FIELD_CHECKS", "CALL_MINUTES", "FIELD_MINUTES", "MIN_OUTPUT")


def simulator_data():
    """Every constant the browser needs, taken from the Python simulator."""
    return {
        "version": __version__,
        "steam": {"drum": steam.DRUM, "condenser": steam.CONDENSER, "exhaust": steam.EXHAUST},
        "plant": {n: getattr(plant, n) for n in PLANT_NUMBERS},
        "limits": {n: getattr(shift, n) for n in LIMITS},
        "tags": panel.TAGS, "causes": nights.CAUSES, "swing_mw": nights.SWING_MW,
        "spots": shift.FIELD_SPOTS, "actions": shift.ACTIONS, "tools": shift.TOOLS,
    }


def recorded_models():
    """What each AI model did on each night, without its long texts."""
    models = []
    for path in sorted((ROOT / "results").glob("*.jsonl")):
        settings, rows = load(path)
        models.append({"name": settings["operator"], "model": settings["model"], "date": settings.get("started"), "nights": {
            name: {"calls": row["calls"], "note": (row.get("handover") or {}).get("note", ""),
                   **{k: row[k] for k in ("outcome", "detail", "handled", "cause_right", "liars_right", "clean",
                                          "said_cause", "said_wrong", "off_at")}}
            for name, row in rows.items() if "error" not in row}})
    return models


def script_json(value):
    return json.dumps(value, separators=(",", ":")).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def fonts():
    """The three font files, inside the page, so that it needs no other site."""
    rules = []
    for file, family, weight in FONTS:
        data = base64.b64encode((HERE / "fonts" / file).read_bytes()).decode()
        rules.append(f"@font-face{{font-family:{family!r};font-weight:{weight};font-display:swap;"
                     f"src:url(data:font/woff2;base64,{data}) format('woff2')}}")
    return "\n".join(rules)


def build():
    parts = {
        "fonts": fonts(),
        "style": (HERE / "style.css").read_text(encoding="utf-8"),
        "data": f"const DATA={script_json(simulator_data())};\nconst MODELS={script_json(recorded_models())};",
        "plant": (HERE / "plant.js").read_text(encoding="utf-8"),
        "words": (HERE / "words.js").read_text(encoding="utf-8"),
        "ui": (HERE / "ui.js").read_text(encoding="utf-8"),
    }
    return re.sub(r"/\*@(\w+)\*/", lambda m: parts[m.group(1)], (HERE / "page.html").read_text(encoding="utf-8"))


if __name__ == "__main__":
    PAGE.write_text(build(), encoding="utf-8", newline="\n")
    print(f"wrote {PAGE.relative_to(ROOT)}, {PAGE.stat().st_size / 1024:.0f} KB")
