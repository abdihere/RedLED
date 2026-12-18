"""End-to-end tests against the simulated board (redled.sim)."""
import csv
import json
import time

import pytest

from redled import link
from redled.board import connect
from redled.calibrate import measure
from redled.sim import SimulatedSerial


def wait_for(cond, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def drain(board):
    out = []
    while not board.events.empty():
        out.append(board.events.get_nowait())
    return out


@pytest.fixture
def board():
    b = connect("SIM")
    yield b
    b.close()


@pytest.mark.parametrize("err,lo,hi", [(1.0, 38400, 38400), (1.03, 39216, 40816), (0.97, 37037, 38400)])
def test_auto_baud_finds_a_clean_speed(err, lo, hi):
    s = SimulatedSerial(clock_error=err)
    try:
        b, info = link.auto_baud(s)
        assert lo <= b <= hi
        assert info["V"] == 6
    finally:
        s.close()


def test_no_board_explains():
    class Silent(object):
        port = "COM9"
        in_waiting = 0
        baudrate = 38400

        def read(self, n=1):
            time.sleep(0.01)
            return b""

        def write(self, d):
            return len(d)

        def reset_input_buffer(self):
            pass

    with pytest.raises(link.LinkError) as e:
        link.auto_baud(Silent())
    assert "Nothing received" in str(e.value)


def test_settings_and_markers(board):
    assert board.state["H"] == 40 and board.state["S"] == 1
    board.set_hz(60)
    board.set_level(10)
    assert wait_for(lambda: board.state["H"] == 60 and board.state["L"] == 10)
    time.sleep(2.2)
    f = board.measured_hz(window=2.0)
    assert f == pytest.approx(60.0, rel=0.02)
    assert board.stats["lost"] == 0 and board.stats["garbled"] == 0


def test_stop_start_restarts_numbering(board):
    board.stop()
    assert wait_for(lambda: board.state["S"] == 0)
    time.sleep(0.5)
    c = board.cycles
    time.sleep(0.3)
    assert board.cycles == c                       # nothing while stopped
    assert board.stats["stalls"] == 0              # stopped is not a stall
    board.start()
    assert wait_for(lambda: board.cycles > c + 5)
    assert board.stats["lost"] == 0


def test_reset_is_detected_and_settings_restored(board):
    board.set_hz(55)
    board.set_lock(True)
    assert wait_for(lambda: board.state["H"] == 55)
    # reset before the board saved Hz (it saves 2 s after a change): it comes back at 40
    board.ser.sim_reset("B")
    assert wait_for(lambda: board.stats["resets"] == 1)
    assert wait_for(lambda: board.state["H"] == 55 and board.state["K"] == 1, timeout=3)
    kinds = [e.kind for e in drain(board)]
    assert "reset" in kinds
    assert wait_for(lambda: "restored" in [e.kind for e in drain(board)], timeout=3)


def test_stall_and_resume(board):
    time.sleep(0.3)
    board.ser.sim_pause(0.8)
    assert wait_for(lambda: board.stats["stalls"] == 1, timeout=2)
    assert wait_for(lambda: any(e.kind == "resume" for e in drain(board)), timeout=2)


def test_timed_run_stops_by_itself(board):
    board.start(duration=0.6)
    assert wait_for(lambda: board.state["S"] == 0, timeout=3)


def test_recording(tmp_path, board):
    rec = board.start_recording(str(tmp_path), {"subject": "M7"})
    board.mark("drug in")
    time.sleep(0.5)
    board.set_hz(45)
    time.sleep(0.3)
    board.stop_recording()
    rows = list(csv.DictReader(open(rec.csv_path)))
    events = [r["event"] for r in rows]
    assert events[0] == "recording" and events[-1] == "recording"
    assert "marker" in events and "rise" in events and "hz" in events
    rises = [int(r["value"]) for r in rows if r["event"] == "rise"]
    assert rises == list(range(rises[0], rises[0] + len(rises)))
    meta = json.load(open(rec.json_path))
    assert meta["subject"] == "M7" and meta["firmware"] == 6
    assert meta["summary"]["lost"] == 0


def test_calibration_finds_the_real_clock():
    b = connect("SIM:1.025")          # chip 2.5 % fast, nothing stored yet
    try:
        b.set_hz(60)
        assert wait_for(lambda: b.state["H"] == 60)
        time.sleep(0.3)
        r = measure(b, seconds=4.0)
        assert r["clock"] == pytest.approx(8200000, rel=0.002)
        assert r["measured_hz"] == pytest.approx(60 * 1.025, rel=0.003)
        b.set_clock(r["clock"])
        assert wait_for(lambda: b.state["T"] == int(round(r["clock"])))
        time.sleep(0.3)
        r2 = measure(b, seconds=4.0)
        assert r2["measured_hz"] == pytest.approx(60.0, rel=0.002)
    finally:
        b.close()
