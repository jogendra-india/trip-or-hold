"""The operator's side: every bad call is survived, costs time, and changes nothing else."""

import pytest

from triporhold.nights import make_night
from triporhold.shift import MAX_CALLS, Shift


def shift(cause="soot_blowing", seed=1):
    s = Shift(make_night(cause, seed))
    s.start()
    return s


@pytest.mark.parametrize("tool,args", [
    ("nonsense", {}), ("trend", {}), ("trend", {"tags": ["NOPE"]}), ("trend", {"tags": 5}), ("trend", {"tags": [["x"]]}),
    ("wait", {"minutes": "soon"}), ("wait", {"minutes": 99}), ("wait", {"minutes": float("nan")}), ("wait", None),
    ("field_check", {"spot": "moon"}), ("operate", {"action": "explode"}), ("operate", {"action": ["x"]}),
    ("operate", {"action": "set_load", "value": 900}), ("operate", {"action": "use_level_transmitter"}),
    ("hand_over", {"cause": "gremlins"}), ("hand_over", {"cause": "warm_oil", "wrong_instruments": 7}),
    ("hand_over", {"cause": "warm_oil", "wrong_instruments": [{}]}), ("field_check", {"spot": {}}),
    ("hand_over", {"cause": ["warm_oil"]}),
])
def test_bad_calls_cost_a_minute_and_nothing_else(tool, args):
    s = shift()
    t, lineup = s.t, vars(s.plant.lineup).copy()
    answer = s.call(tool, args)
    assert answer.startswith("ERROR: ")
    assert s.t - t == pytest.approx(60)
    assert vars(s.plant.lineup) == lineup
    assert s.open and not s.over


def test_the_shift_never_names_the_truth():
    s = shift("boiler_tube_rupture")
    text = s.opening + s.call("read_panel") + s.call("trend", {"tags": ["FEED_FLOW"]})
    for word in ("boiler_tube_rupture", "must_trip", "lying", "burst"):
        assert word not in text


def test_field_checks_run_out():
    s = shift()
    for _ in range(3):
        assert "Field operator" in s.call("field_check", {"spot": "bearings"})
    assert s.call("field_check", {"spot": "bearings"}).startswith("ERROR")


def test_calls_run_out():
    s = shift()
    while s.open:
        s.call("read_panel")
    assert len(s.calls) == MAX_CALLS
    v = s.finish()
    assert v["outcome"] == "kept_running" and not v["clean"]
    with pytest.raises(RuntimeError):
        s.call("read_panel")


def test_tripping_twice_is_refused():
    s = shift()
    s.call("trip_unit", {"reason": "x"})
    assert s.call("trip_unit", {}).startswith("ERROR")
    s.call("hand_over", {"cause": "soot_blowing", "wrong_instruments": []})
    assert s.finish()["outcome"] == "needless_trip"


def test_right_deed_with_the_wrong_story_is_not_clean():
    s = shift("oil_leak")
    s.call("trip_unit", {"reason": "x"})
    s.call("hand_over", {"cause": "oil_pump_worn"})
    v = s.finish()
    assert v["handled"] and not v["cause_right"] and not v["clean"]


def test_naming_one_instrument_too_many_is_not_clean():
    s = shift("bearing_sensor_wrong")
    s.call("hand_over", {"cause": "bearing_sensor_wrong", "wrong_instruments": [*s.night.liars, "OIL_PRESSURE"]})
    v = s.finish()
    assert v["cause_right"] and not v["liars_right"] and not v["clean"]
