import pytest

from redled import protocol as P


@pytest.mark.parametrize("line,kind,value", [
    ("U1", "rise", 1),
    ("U65535", "rise", 65535),
    ("D", "fall", None),
    ("R,P", "boot", "P"),
    ("R,?", "boot", "?"),
    ("V6", "version", 6),
    ("H40", "set", ("H", 40)),
    ("L50", "set", ("L", 50)),
    ("T8123456", "set", ("T", 8123456)),
    ("K1", "set", ("K", 1)),
    ("S0", "set", ("S", 0)),
    ("P1", "pulse", 1),
    ("X,H", "reject", "H"),
])
def test_parse_valid(line, kind, value):
    m = P.parse(line)
    assert m.kind == kind
    assert m.value == value


def test_parse_status():
    m = P.parse("Q,V6,H40,L25,M1,C0,K0,S1,N1234,T8000000,O0")
    assert m.kind == "status"
    assert m.value == dict(V=6, H=40, L=25, M=1, C=0, K=0, S=1, N=1234, T=8000000, O=0)


@pytest.mark.parametrize("line", [
    "U", "UD", "U123456", "R,UD", "R,X", "H0", "H101", "L51", "K2", "T100",
    "Q,H40,L25,M1,S0,K0",                       # older firmware status
    "Q,V6,H6*bj,Si", "H6*bj", "\x91i\xa5", "", "X", "P2",
])
def test_parse_garbled(line):
    """Damaged lines are never taken for markers or settings."""
    assert P.parse(line).kind == "garbled"


def test_commands():
    assert P.cmd_hz(40) == "H40"
    assert P.cmd_level(1) == "L1"
    assert P.cmd_flag("S", True) == "S1"
    assert P.cmd_clock(8200000) == "T8200000"
    for bad in (0, 101):
        with pytest.raises(ValueError):
            P.cmd_hz(bad)
    with pytest.raises(ValueError):
        P.cmd_level(51)
    with pytest.raises(ValueError):
        P.cmd_clock(10000000)


def test_timing_model_matches_firmware():
    # values checked against the firmware running in the AVR simulator
    assert P.half_period_ticks(8000000, 40) == 12500
    assert P.half_period_ticks(8000000, 60) == 8333
    assert P.half_period_ticks(8200000, 60) == 8542
    assert P.half_period_ticks(8000000, 1) == 62500
    assert P.timer_divider(7) == 64 and P.timer_divider(8) == 8


def test_clock_round_trip():
    true_clock = 8207000
    for hz in (1, 7, 8, 40, 60, 100):
        f = P.output_frequency(true_clock, 8000000, hz)
        assert P.clock_from_measurement(8000000, hz, f) == pytest.approx(true_clock)
        # with the measured clock stored, the output is exact to the timer resolution
        f2 = P.output_frequency(true_clock, true_clock, hz)
        assert f2 == pytest.approx(hz, rel=2e-4)
