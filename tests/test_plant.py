"""Mass and energy must add up, and a healthy unit must stay boring."""

import pytest

from triporhold.panel import LEVELS, AlarmPanel, Instruments, true_readings
from triporhold.plant import BOILER_EFF, DT, settled_plant


def drive(plant, minutes, each=lambda p: None):
    for _ in range(int(minutes * 60 / DT)):
        plant.step({"DRUM_LEVEL": plant.level, "STEAM_TEMP": plant.steam_temp, "STEAM_FLOW": plant.flows["steam_flow"]})
        each(plant)


def test_healthy_unit_is_steady_and_quiet():
    plant, panel = settled_plant(), AlarmPanel()
    eyes, t = Instruments("healthy"), 0.0
    for _ in range(int(7200 / DT)):
        r = eyes.read(true_readings(plant))
        t += DT
        assert not panel.update(r, t)
        plant.step({"DRUM_LEVEL": sorted(r[x] for x in LEVELS)[1], "STEAM_TEMP": r["STEAM_TEMP_A"], "STEAM_FLOW": r["STEAM_FLOW"]})
    assert plant.flows["power"] == pytest.approx(200, abs=1)
    assert plant.pressure == pytest.approx(14, abs=0.1)
    assert plant.steam_temp == pytest.approx(540, abs=2)
    assert abs(plant.level) < 5


def test_energy_balance_at_steady_state():
    p = settled_plant()
    x = p.flows
    heat_in = p.fuel * BOILER_EFF
    # what leaves: shaft work, heat to the river, and the hot water blown down (made up cold)
    out = x["work_mw"] + x["rejected"] + x["lost"] * x["h_f"] / 1000
    assert heat_in == pytest.approx(out, rel=0.01)


def test_water_balance_with_a_leak():
    p = settled_plant()
    p.faults.drain_leak = 20.0
    drum0, tank0 = p.water_error, p.tank
    gone = made = 0.0

    def book(p):
        nonlocal gone, made
        gone += p.flows["lost"] * DT
        made += p.makeup * DT
    drive(p, 30, book)
    stored = (p.water_error - drum0) + (p.tank - tank0) * 1000
    assert stored == pytest.approx(made - gone, abs=0.02 * gone)


def test_condensate_follows_the_saturation_line():
    p = settled_plant()
    p.faults.cw_pump_a = 0.6
    drive(p, 20)
    from triporhold.steam import condenser_pressure
    assert p.flows["p_cond"] == pytest.approx(condenser_pressure(p.cond_temp), rel=0.01)
    assert p.cond_temp > 43


def test_soot_blowing_and_tube_leak_both_need_makeup():
    for name, size in (("soot_steam", 12.0), ("tube_leak", 12.0)):
        p = settled_plant()
        setattr(p.faults, name, size)
        drive(p, 30)
        assert p.makeup > 8, name
