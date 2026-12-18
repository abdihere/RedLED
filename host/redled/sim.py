"""A simulated redled board (firmware 6) that behaves like a pyserial port.

Used by the tests, and by the GUI/CLI when the port is "SIM", so the software
can be tried without hardware. It models the parts of the firmware the PC
relies on: the command set, the status line, cycle-numbered flicker markers,
EEPROM persistence, resets, and an RC clock that is off by `clock_error`
(1.02 = 2 % fast), including the serial garbling that causes at the wrong baud.
"""
import bisect
import random
import threading
import time

from . import protocol as P

SIM_PORT = "SIM"


def _uart_decode(data, ratio):
    """What an 8N1 receiver (8x oversampling, majority of 3) reads when the
    transmitter runs `ratio` times faster than the receiver."""
    starts, levels = [], []
    t, bt = 1.0, 1.0 / ratio
    for byte in data:
        for b in [0] + [(byte >> i) & 1 for i in range(8)] + [1]:
            starts.append(t)
            levels.append(b)
            t += bt
    tend = t

    def lv(x):
        i = bisect.bisect_right(starts, x) - 1
        return 1 if i < 0 or x >= tend else levels[i]

    dt, mid = 1.0 / 8, (3, 4, 5)
    x, prev, out = 0.0, 1, bytearray()
    while x < tend + 1:
        level = lv(x)
        if prev == 1 and level == 0:
            t0 = x
            if sum(lv(t0 + k * dt) for k in mid) >= 2:
                prev, x = level, x + dt
                continue
            bits = [1 if sum(lv(t0 + i + k * dt) for k in mid) >= 2 else 0 for i in range(1, 10)]
            out.append(sum(b << i for i, b in enumerate(bits[:8])))
            x = t0 + 9 + mid[-1] * dt + dt
            prev = lv(x - dt)
            continue
        prev, x = level, x + dt
    return bytes(out)


class SimulatedSerial(object):
    """Drop-in for serial.Serial connected to a redled board."""

    def __init__(self, clock_error=1.0, port=SIM_PORT, seed=None):
        self.port = port
        self.timeout = 0.05
        self.dtr = False
        self.rts = False
        self.is_open = True
        self._baudrate = P.BAUD
        self.true_clock = P.NOMINAL_CLOCK * clock_error
        self._rnd = random.Random(seed)
        self._cv = threading.Condition()
        self._out = bytearray()
        self._rx = bytearray()
        self._eeprom = {"H": 40, "L": 25, "M": 1, "C": 0, "K": 0, "S": 1, "T": P.NOMINAL_CLOCK}
        self._paused_until = 0.0
        self._stop = False
        with self._cv:
            self._boot("P")
        self._thread = threading.Thread(target=self._run, name="redled-sim", daemon=True)
        self._thread.start()

    # ---- pyserial interface ---------------------------------------------
    @property
    def baudrate(self):
        return self._baudrate

    @baudrate.setter
    def baudrate(self, value):
        self._baudrate = int(value)

    @property
    def in_waiting(self):
        with self._cv:
            return len(self._out)

    def read(self, size=1):
        deadline = time.monotonic() + (self.timeout or 0)
        with self._cv:
            while not self._out and not self._stop:
                left = deadline - time.monotonic()
                if left <= 0:
                    break
                self._cv.wait(left)
            data = bytes(self._out[:size])
            del self._out[:size]
            return data

    def write(self, data):
        data = bytes(data)
        if not self._link_ok():
            data = _uart_decode(data, 1.0 / self._ratio())
        with self._cv:
            self._rx.extend(data)
            self._cv.notify_all()
        return len(data)

    def flush(self):
        pass

    def reset_input_buffer(self):
        with self._cv:
            del self._out[:]

    def close(self):
        self._stop = True
        self.is_open = False
        with self._cv:
            self._cv.notify_all()

    # ---- test hooks -------------------------------------------------------
    def sim_reset(self, cause="?"):
        """Reboot the simulated chip (settings come back from 'EEPROM')."""
        with self._cv:
            self._boot(cause)

    def sim_pause(self, seconds):
        """Stop the flicker output for a while (a stalled stimulus)."""
        self._paused_until = time.monotonic() + seconds

    # ---- the board ----------------------------------------------------------
    def _board_baud(self):
        clock = self._eeprom["T"]
        ubrr = (clock + 4 * P.BAUD) // (8 * P.BAUD) - 1
        return self.true_clock / (8.0 * (ubrr + 1))

    def _ratio(self):
        return self._board_baud() / float(self._baudrate)

    def _link_ok(self):
        return 0.965 <= self._ratio() <= 1.02

    def _emit(self, text):
        data = (text + "\n").encode()
        if not self._link_ok():
            data = _uart_decode(data, self._ratio())
        self._out.extend(data)
        self._cv.notify_all()

    def _boot(self, cause):
        s = self._eeprom
        self.hz, self.level, self.mode = s["H"], s["L"], s["M"]
        self.centre, self.lock, self.clock = s["C"], s["K"], s["T"]
        self.running = 0
        self.cycles = 0
        self.dropped = 0
        self._rx = bytearray()
        self._dirty_at = None
        self._emit("R,%s" % cause)
        self._emit("V6")
        if s["S"]:
            self._start()
        self._next_pulse = time.monotonic() + self._interval() if self.centre else None
        self._pulse_off = None
        self._emit(self._status())

    def _interval(self):
        return float(self._rnd.randint(5, 9))

    def _half_period(self):
        n = P.half_period_ticks(self.clock, self.hz)
        return n * P.timer_divider(self.hz) / self.true_clock

    def _start(self):
        self.running = 1
        self.cycles = 0
        self.level_high = 0
        self._next_edge = time.monotonic() + 2e-6

    def _status(self):
        return "Q,V6,H%d,L%d,M%d,C%d,K%d,S%d,N%d,T%d,O%d" % (
            self.hz, self.level, self.mode, self.centre, self.lock, self.running,
            self.cycles % 65536, self.clock, self.dropped)

    def _command(self, line):
        c, arg = line[:1], line[1:]
        num = arg.isdigit() and len(arg) <= 9
        v = int(arg) if num else None
        bit = num and v in (0, 1)
        e = self._eeprom
        if c == "?" and not arg:
            self._emit(self._status())
        elif c == "H" and num and P.HZ_MIN <= v <= P.HZ_MAX:
            self.hz = v
            self._dirty_at = time.monotonic()
            self._emit("H%d" % v)
        elif c == "L" and num and P.LEVEL_MIN <= v <= P.LEVEL_MAX:
            self.level = v
            self._dirty_at = time.monotonic()
            self._emit("L%d" % v)
        elif c == "C" and bit:
            self.centre = e["C"] = v
            self._next_pulse = time.monotonic() + self._interval() if v else None
            if not v and self._pulse_off:
                self._pulse_off = None
                self._emit("P0")
            self._emit("C%d" % v)
        elif c == "K" and bit:
            self.lock = e["K"] = v
            self._emit("K%d" % v)
        elif c == "M" and bit:
            self.mode = e["M"] = v
            self._emit("M%d" % v)
        elif c == "S" and bit:
            if v and not self.running:
                self._start()
            if not v:
                self.running = 0
            e["S"] = v
            self._emit("S%d" % v)
        elif c == "T" and num and P.CLOCK_MIN <= v <= P.CLOCK_MAX:
            self.clock = e["T"] = v
            self._emit("T%d" % v)
        elif c == "Z" and not arg:
            for line2 in ("K0", "C0", "M1", "L%d" % 25, "H%d" % 40, "S1"):
                self._command(line2)
            self._emit(self._status())
        else:
            self._emit("X,%s" % (c if c and " " <= c <= "~" else "?"))

    def _run(self):
        while not self._stop:
            now = time.monotonic()
            with self._cv:
                while b"\n" in self._rx:
                    raw, _, rest = bytes(self._rx).partition(b"\n")
                    self._rx = bytearray(rest)
                    line = raw.decode("latin-1").strip()
                    if line:
                        self._command(line)
                if self._dirty_at and now - self._dirty_at >= 2.0:
                    self._eeprom["H"], self._eeprom["L"] = self.hz, self.level
                    self._dirty_at = None
                if self.running and now >= self._next_edge:
                    if now < self._paused_until:
                        self._next_edge = self._paused_until
                    else:
                        self.level_high ^= 1
                        if self.level_high:
                            self.cycles += 1
                            self._emit("U%d" % (self.cycles % 65536))
                        else:
                            self._emit("D")
                        self._next_edge += self._half_period()
                        if now - self._next_edge > 0.5:       # we fell behind (debugger, sleep)
                            self._next_edge = now
                if self._next_pulse and now >= self._next_pulse:
                    self._emit("P1")
                    self._pulse_off = now + 0.25
                    self._next_pulse = None
                if self._pulse_off and now >= self._pulse_off:
                    self._emit("P0")
                    self._pulse_off = None
                    if self.centre:
                        self._next_pulse = now + self._interval()
                wake = [now + 0.01]
                if self.running:
                    wake.append(self._next_edge)
                if self._next_pulse:
                    wake.append(self._next_pulse)
                if self._pulse_off:
                    wake.append(self._pulse_off)
                delay = max(0.0, min(wake) - time.monotonic())
                if delay > 0:
                    self._cv.wait(delay)
