"""Saturation properties of water and steam, by linear interpolation.

The table was generated from the IAPWS-IF97 formulation (the public
international standard for water and steam). tests/test_steam.py checks it
against an independent IF97 implementation when that package is installed.
"""

from bisect import bisect_right

# pressure MPa, temperature C, liquid enthalpy, vapour enthalpy (kJ/kg), liquid density kg/m3
DRUM = [
    (10.0, 311.00, 1407.9, 2725.5, 688.4),
    (11.0, 318.08, 1450.3, 2706.4, 671.8),
    (12.0, 324.68, 1491.3, 2685.6, 655.2),
    (13.0, 330.86, 1531.4, 2662.9, 638.4),
    (14.0, 336.67, 1570.9, 2638.1, 621.2),
    (15.0, 342.16, 1610.2, 2610.9, 603.5),
    (16.0, 347.36, 1649.7, 2580.8, 585.0),
    (17.0, 352.29, 1690.0, 2547.4, 565.2),
    (18.0, 356.99, 1732.0, 2509.5, 543.6),
]

# saturation temperature C, pressure kPa
CONDENSER = [
    (20.0, 2.3393), (25.0, 3.1700), (30.0, 4.2470), (35.0, 5.6291),
    (40.0, 7.3851), (45.0, 9.5953), (50.0, 12.352), (55.0, 15.762),
    (60.0, 19.946), (65.0, 25.041), (70.0, 31.201), (75.0, 38.595),
    (80.0, 47.415), (90.0, 70.182), (100.0, 101.42),
]

# condenser pressure kPa, enthalpy of turbine exhaust at design inlet (kJ/kg)
# 13 MPa / 540 C inlet, extraction at 1 MPa, 86 % isentropic efficiency
EXHAUST = [
    (4.0, 2156.8), (6.0, 2195.8), (8.0, 2224.4), (11.0, 2257.0),
    (15.0, 2289.8), (18.0, 2309.6), (22.0, 2331.7), (30.0, 2366.9),
]


def _interp(table, x, col):
    keys = [row[0] for row in table]
    i = min(max(bisect_right(keys, x) - 1, 0), len(table) - 2)
    a, b = table[i], table[i + 1]
    return a[col] + (b[col] - a[col]) * (x - a[0]) / (b[0] - a[0])


def drum(p_mpa):
    """(temperature, liquid enthalpy, vapour enthalpy, liquid density) at drum pressure."""
    return tuple(_interp(DRUM, p_mpa, c) for c in (1, 2, 3, 4))


def condenser_pressure(t_sat_c):
    return _interp(CONDENSER, t_sat_c, 1)


def exhaust_enthalpy(p_kpa):
    return _interp(EXHAUST, p_kpa, 1)
