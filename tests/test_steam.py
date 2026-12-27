"""The steam tables against an independent IAPWS-IF97 implementation."""

import pytest

from triporhold import steam

iapws = pytest.importorskip("iapws")


@pytest.mark.parametrize("p", [10.4, 11.3, 13.1, 14.0, 15.2])
def test_drum(p):
    t, h_f, h_g, rho = steam.drum(p)
    f, g = iapws.IAPWS97(P=p, x=0), iapws.IAPWS97(P=p, x=1)
    assert t == pytest.approx(f.T - 273.15, abs=0.5)
    assert h_f == pytest.approx(f.h, rel=0.005)
    assert h_g == pytest.approx(g.h, rel=0.005)
    assert rho == pytest.approx(f.rho, rel=0.01)


@pytest.mark.parametrize("t", [31.0, 38.5, 41.5, 47.0, 58.0])
def test_condenser(t):
    p = iapws.IAPWS97(T=t + 273.15, x=0).P * 1000
    assert steam.condenser_pressure(t) == pytest.approx(p, rel=0.02)


def test_live_and_feed_enthalpies():
    from triporhold import plant
    assert plant.H_LIVE == pytest.approx(iapws.IAPWS97(P=13, T=813.15).h, rel=0.005)
    assert plant.H_FEED == pytest.approx(iapws.IAPWS97(P=1, x=0).h, rel=0.005)
