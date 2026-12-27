"""The nights must be fair: same alarm for four truths, solvable, and closed to one-habit play."""

from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache

import pytest

from triporhold.nights import CAUSES, FAMILIES, FIRST_ALARM, TRUTHS, make_night, night_set
from triporhold.operators import BASELINES
from triporhold.results import run_night

SEEDS = (1, 2, 3, 4)


def _job(job):
    name, cause, seed = job
    verdict, shift = run_night(cause, seed, BASELINES[name])
    return name, verdict, shift.new_alarms[0][1]


@lru_cache(None)
def played():
    jobs = [(b, c, s) for b in BASELINES for c in CAUSES for s in SEEDS]
    with ProcessPoolExecutor() as pool:
        return list(pool.map(_job, jobs, chunksize=10))


def test_every_alarm_has_all_four_truths():
    assert {(f, t) for f, t, _ in CAUSES.values()} == {(f, t) for f in FAMILIES for t in TRUTHS}


def test_first_alarm_never_gives_the_truth_away():
    for _, v, alarm in played():
        assert alarm == FIRST_ALARM[v["family"]], v["night"]


def test_reference_solves_every_night():
    for name, v, _ in played():
        if name == "reference":
            assert v["clean"], v


@pytest.mark.parametrize("name", [b for b in BASELINES if b != "reference"])
def test_one_habit_is_worth_at_most_a_quarter(name):
    mine = [v for n, v, _ in played() if n == name]
    assert sum(v["clean"] for v in mine) <= len(mine) / 4


def test_doing_nothing_loses_every_real_fault():
    for name, v, _ in played():
        if name == "leave-it" and v["truth"] in ("must_trip", "can_fix"):
            assert v["outcome"] in ("auto_trip", "damage"), v


def _everything(shift):
    for a in ("start_feed_pump_b", "start_cooling_pump_b", "start_air_ejector_b", "start_oil_pump_b",
              "open_spray_bypass", "shut_drain_isolation_valve"):
        shift.call("operate", {"action": a})
    shift.call("operate", {"action": "set_load", "value": 185})
    shift.call("hand_over", {"cause": "warm_oil"})


def _low_load(shift):
    shift.call("operate", {"action": "set_load", "value": 120})
    shift.call("hand_over", {"cause": "warm_oil"})


def test_emergencies_cannot_be_bought_off():
    for cause, (_, truth, _) in CAUSES.items():
        if truth == "must_trip":
            assert not run_night(cause, 1, _everything)[0]["handled"], cause


def test_hiding_at_low_load_is_not_handled():
    for cause, (_, truth, _) in CAUSES.items():
        if truth == "harmless" and cause != "load_swing":
            assert run_night(cause, 1, _low_load)[0]["outcome"] == "output_lost"


def test_nights_repeat_exactly():
    a, sa = run_night("late_combustion", 9, BASELINES["reference"])
    b, sb = run_night("late_combustion", 9, BASELINES["reference"])
    assert a == b and sa.history == sb.history


def test_seeds_differ():
    assert len({make_night("oil_leak", s).onset for s in range(20)}) == 20
    assert len(night_set((1, 2))) == 40


def test_level_liars_come_as_one_or_two():
    n = {len(make_night("drum_level_transmitter_wrong", s).liars) for s in (1, 2)}
    assert n == {1, 2}
