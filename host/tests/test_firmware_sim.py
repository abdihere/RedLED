"""Integration tests: the PC software against the real compiled firmware,
running in real time in the simavr AVR simulator (firmware/test/simbridge).

Skipped unless REDLED_SIMBRIDGE (the simbridge binary) and REDLED_ELF (the
firmware ELF) are set, e.g.

  make -C firmware all && make -C firmware/test
  REDLED_SIMBRIDGE=firmware/test/build/simbridge REDLED_ELF=firmware/build/redled.elf pytest host/tests
"""
import os
import signal
import subprocess
import time

import pytest

from redled.board import connect
from redled.calibrate import measure

BRIDGE = os.environ.get("REDLED_SIMBRIDGE")
ELF = os.environ.get("REDLED_ELF")
pytestmark = pytest.mark.skipif(not (BRIDGE and ELF), reason="REDLED_SIMBRIDGE / REDLED_ELF not set")


def wait_for(cond, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


@pytest.fixture(scope="module")
def board():
    p = subprocess.Popen([BRIDGE, ELF], stdout=subprocess.PIPE, universal_newlines=True)
    port = None
    for _ in range(10):
        line = p.stdout.readline().strip()
        if line.startswith("/dev/"):
            port = line
            break
    assert port, "simbridge did not report its port"
    b = connect(port)
    b.bridge = p
    yield b
    b.close()
    p.terminate()
    p.wait(timeout=5)


def test_status_and_settings(board):
    assert board.firmware == 6
    board.set_hz(40)
    board.set_level(20)
    board.set_lock(True)
    assert wait_for(lambda: board.state["H"] == 40 and board.state["L"] == 20 and board.state["K"] == 1)
    assert board.state["S"] == 1


def test_measured_frequency(board):
    for hz in (40, 60, 7):
        board.set_hz(hz)
        assert wait_for(lambda: board.state["H"] == hz)
        time.sleep(3.5)
        f = board.measured_hz(window=3.0)
        assert f == pytest.approx(hz, rel=0.01), "set %d Hz, measured %s" % (hz, f)
    assert board.stats["lost"] == 0 and board.stats["garbled"] == 0


def test_stop_start(board):
    board.set_hz(40)
    board.stop()
    assert wait_for(lambda: board.state["S"] == 0)
    c = board.cycles
    time.sleep(0.5)
    assert board.cycles == c and board.stats["stalls"] == 0
    board.start()
    assert wait_for(lambda: board.cycles > c + 10)


def test_reset_is_recovered(board):
    board.set_hz(55)
    assert wait_for(lambda: board.state["H"] == 55)
    resets = board.stats["resets"]
    board.bridge.send_signal(signal.SIGUSR1)          # reset before Hz was saved (2 s)
    assert wait_for(lambda: board.stats["resets"] == resets + 1)
    assert wait_for(lambda: board.state["H"] == 55 and board.state["K"] == 1, timeout=4)
    time.sleep(2.0)
    assert board.measured_hz(window=1.5) == pytest.approx(55, rel=0.01)


def test_calibration_on_an_exact_clock(board):
    board.set_hz(40)
    assert wait_for(lambda: board.state["H"] == 40)
    time.sleep(0.5)
    r = measure(board, seconds=5.0)
    # the simulated chip runs at exactly 8 MHz in real time
    assert abs(r["error_ppm"]) < 5000
    assert r["lost_markers"] == 0
