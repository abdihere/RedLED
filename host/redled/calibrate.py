"""Clock calibration: measure the flicker frequency against the PC clock and
work out the chip's real oscillator frequency.

The board's RC oscillator is only accurate to a few percent. The firmware
computes the flicker period from the clock value stored in its EEPROM (T),
so once the real clock is stored, every frequency is exact to about 0.01 %
(the accuracy of the PC's own clock, typically better than 0.005 %).

The fit is a straight line through (arrival time, cycle number) of every
rising-edge marker, so USB latency jitter averages out; a 60 s measurement
at 40 Hz uses 2400 points.
"""
import math
import time

from . import protocol as P


def fit_rate(points):
    """Least-squares slope (cycles per second) and the RMS timing residual (s)."""
    n = len(points)
    if n < 3:
        raise ValueError("not enough flicker markers")
    mt = sum(p[0] for p in points) / n
    mc = sum(p[1] for p in points) / n
    sxx = sum((p[0] - mt) ** 2 for p in points)
    sxy = sum((p[0] - mt) * (p[1] - mc) for p in points)
    slope = sxy / sxx
    # residuals in time: how far each marker arrived from the fitted line
    res = [(p[0] - mt) - (p[1] - mc) / slope for p in points]
    rms = math.sqrt(sum(r * r for r in res) / n)
    return slope, rms


class Cancelled(Exception):
    pass


def measure(board, seconds=60.0, progress=None, cancelled=None):
    """Measure for `seconds` while the stimulus runs; returns a result dict.

    progress(fraction) is called about 4 times a second; cancelled() may
    return True to abort (raises Cancelled)."""
    if not board.state.get("S"):
        raise ValueError("start the stimulus first")
    hz = board.state["H"]
    assumed = board.state["T"]
    before = dict(board.stats)
    t_start = board.now() + 0.5
    t_end = t_start + seconds
    while board.now() < t_end:
        if cancelled and cancelled():
            raise Cancelled()
        if progress:
            progress(max(0.0, min(1.0, (board.now() - t_start) / seconds)))
        time.sleep(0.25)
    pts = board.rises_since(t_start)
    after = dict(board.stats)
    problems = [k for k in ("resets", "stalls") if after[k] != before[k]]
    if problems:
        raise ValueError("the measurement was disturbed (%s); try again" % ", ".join(problems))
    if board.state.get("H") != hz or board.state.get("T") != assumed:
        raise ValueError("the frequency or clock changed during the measurement; try again")
    f, rms = fit_rate(pts)
    clock = P.clock_from_measurement(assumed, hz, f)
    return {
        "set_hz": hz,
        "measured_hz": f,
        "cycles": len(pts),
        "seconds": pts[-1][0] - pts[0][0],
        "jitter_ms": rms * 1000.0,
        "assumed_clock": assumed,
        "clock": clock,
        "error_ppm": (clock / assumed - 1.0) * 1e6,
        "frequency_error_percent": (f / hz - 1.0) * 100.0,
        "lost_markers": after["lost"] - before["lost"],
    }


def describe(r):
    return ("set %d Hz, measured %.4f Hz (%+.3f %%) over %.0f s, %d cycles, jitter %.2f ms\n"
            "chip clock %.0f Hz (stored value %d, %+.0f ppm)"
            % (r["set_hz"], r["measured_hz"], r["frequency_error_percent"], r["seconds"],
               r["cycles"], r["jitter_ms"], r["clock"], r["assumed_clock"], r["error_ppm"]))
