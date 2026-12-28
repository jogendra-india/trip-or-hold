"""The browser game must run the same nights as the Python simulator, and the built page must be current."""

import json
import random
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from triporhold.nights import CAUSES
from triporhold.operators import BASELINES
from triporhold.panel import ALARMS, TAGS
from triporhold.results import load, playback, run_night
from triporhold.shift import ACTIONS, FIELD_SPOTS

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "game"))
import build  # noqa: E402

node = shutil.which("node")
needs_node = pytest.mark.skipif(not node, reason="needs Node.js")


def in_browser_plant(nights):
    text = json.dumps({"data": build.simulator_data(), "nights": nights})
    done = subprocess.run([node, str(ROOT / "game" / "check.js")], input=text, capture_output=True, text=True,
                          encoding="utf-8", check=True)
    return [json.loads(line) for line in done.stdout.splitlines()]


def compare(nights):
    """Each night is (verdict, shift) from Python. Everything but the last digits of a float must be equal."""
    answers = in_browser_plant([{"cause": v["cause"], "seed": v["seed"], "calls": shift.calls} for v, shift in nights])
    assert len(answers) == len(nights)
    for (verdict, shift), got in zip(nights, answers):
        where = verdict["night"]
        assert got["verdict"] == json.loads(json.dumps(verdict)), where
        assert got["events"] == [[t, kind, text] for t, kind, text in shift.events], where
        assert got["times"] == [c["t"] for c in shift.calls], where
        assert got["errors"] == ["error" in c for c in shift.calls], where
        assert len(got["history"]) == len(shift.history), where
        for (t, seen), (t0, readings) in zip(got["history"], shift.history):
            assert t == t0
            assert seen == pytest.approx([readings[tag] for tag in TAGS], rel=1e-7, abs=1e-7), f"{where} at {t}"


@needs_node
@pytest.mark.parametrize("name", BASELINES)
def test_same_verdicts_as_python_on_all_twenty_nights(name):
    compare([run_night(cause, seed, BASELINES[name]) for seed in (1, 2) for cause in CAUSES])


@needs_node
@pytest.mark.parametrize("path", sorted((ROOT / "results").glob("*.jsonl")), ids=lambda p: p.stem)
def test_recorded_model_nights_play_back_in_the_browser_plant(path):
    compare([run_night(r["cause"], r["seed"], playback(r["calls"])) for r in load(path)[1].values()])


def random_calls(rng):
    """A player who presses anything, sensible or not."""
    calls = []
    for _ in range(rng.randrange(1, 28)):
        tool = rng.choice(["read_panel", "trend", "wait", "field_check", "operate", "operate", "wait"] +
                          ["trip_unit"] * (rng.random() < 0.2) + ["no_such_tool"] * (rng.random() < 0.2))
        args = {
            "trend": lambda: {"tags": rng.sample(list(TAGS), rng.randrange(0, 7))},
            "wait": lambda: {"minutes": rng.choice([0, 1, 2.5, 5, "7", 15, 16, None, "soon"])},
            "field_check": lambda: {"spot": rng.choice(FIELD_SPOTS + ("moon",))},
            "operate": lambda: {"action": rng.choice(ACTIONS), "value": rng.choice(["A", "B", "C", "MEDIAN", 120, "165", 201, None])},
        }.get(tool, dict)()
        calls.append({"tool": tool, "args": args})
    if rng.random() < 0.8:
        calls.append({"tool": "hand_over", "args": {"cause": rng.choice(list(CAUSES)),
                                                    "wrong_instruments": rng.sample(list(TAGS), rng.randrange(0, 3))}})
    return calls


@needs_node
def test_random_players_get_the_same_night():
    rng = random.Random(7)
    compare([run_night(rng.choice(list(CAUSES)), rng.randrange(1, 100000), playback(random_calls(rng))) for _ in range(60)])


@needs_node
def test_every_instrument_cause_and_control_has_plain_words():
    script = "process.stdout.write(JSON.stringify(require(process.argv[1])))"
    words = json.loads(subprocess.run([node, "-e", script, str(ROOT / "game" / "words.js")], capture_output=True, check=True).stdout)
    assert set(words["tags"]) == set(words["steps"]) == set(TAGS)
    assert set(words["causes"]) == set(CAUSES)
    assert set(words["spots"]) == set(FIELD_SPOTS)
    assert set(words["actions"]) == set(ACTIONS)
    assert set(words["alarms"]) == {a.name for a in ALARMS}
    zones = words["zones"]
    for key, everything in (("tags", TAGS), ("spots", FIELD_SPOTS), ("actions", ACTIONS)):
        assert sorted(x for z in zones for x in z[key]) == sorted(everything), key
    for cause, text in words["causes"].items():
        assert set(re.findall(r"\[(\w+)\]", text["clue"])) <= set(TAGS), cause


def test_the_twenty_nights_mix_the_alarms():
    order = re.findall(r'"(\w+)"', re.search(r"const ORDER = \[(.*?)\]", (ROOT / "game" / "ui.js").read_text(encoding="utf-8"), re.S).group(1))
    assert sorted(order) == sorted(CAUSES)
    for i in range(0, 20, 5):
        assert len({CAUSES[c][0] for c in order[i:i + 5]}) == 5


def test_page_loads_nothing_from_elsewhere():
    page = build.build()
    assert not re.search(r"""(?:src|href)\s*=\s*["']?(?!data:)[\w/.]|@import|url\((?!data:|#)|fetch\(|XMLHttpRequest|sendBeacon""", page)


def test_page_is_current():
    assert build.PAGE.read_text(encoding="utf-8") == build.build(), "run: python game/build.py"
