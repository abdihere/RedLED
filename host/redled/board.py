"""A connected redled stimulator.

A reader thread parses everything the board sends, keeps track of its state,
supervises the stimulus and writes the recording:

  * reset     the board announces every restart (R,<cause>); the settings the
              PC knew before are re-applied and confirmed
  * stall     no flicker edge for 2.5 periods while the stimulus should run
  * lost      a gap in the cycle numbers (markers lost on the serial line)
  * garbled   a line that is not valid protocol (never taken as a marker)

Notable events are put on Board.events (a queue.Queue of Event) for the
user interface. Board methods may be called from any thread.
"""
import collections
import queue
import threading
import time

from . import protocol as P
from .link import LinkError, auto_baud, open_port, probe
from .recorder import Recorder

Event = collections.namedtuple("Event", "t kind text value")

KEEP_KEYS = ("H", "L", "C", "K", "S", "T")      # settings restored after a reset


def connect(port, baud="auto", report=None):
    """Open the port, find the board's speed and return a running Board."""
    ser = open_port(port)
    try:
        if str(baud) == "auto":
            b, info = auto_baud(ser, report)
        else:
            b = int(baud)
            r = probe(ser, b)
            if not r["info"]:
                raise LinkError("No readable status from the board at %d baud." % b)
            info = r["info"]
        if info["V"] != 6:
            raise LinkError("Firmware version %d; this program needs version 6." % info["V"])
        return Board(ser, b, info)
    except Exception:
        ser.close()
        raise


class Board(object):
    def __init__(self, ser, baud, info):
        self.ser = ser
        self.port = getattr(ser, "port", "?")
        self.baud = baud
        self.t0 = time.perf_counter()
        self.state = dict(info)
        self.firmware = info["V"]
        self.want = {k: info[k] for k in KEEP_KEYS}
        self.events = queue.Queue()
        self.recorder = None
        self.stats = {"resets": 0, "stalls": 0, "lost": 0, "garbled": 0, "rejects": 0}
        self.cycles = 0                      # rising edges counted in this connection
        self.connected = True
        self.error = None

        self._wlock = threading.Lock()
        self._slock = threading.RLock()
        self._rises = collections.deque(maxlen=20000)   # (t, cycle in the current run)
        self._run_cycle = 0
        self._last_n = None
        self._last_rise_t = None
        self._run_started_t = self.now() if info["S"] else None
        self._new_run = True
        self._stalled_since = None
        self._last_garble_t = -10.0
        self._restore_at = None
        self._verify_at = None
        self._restore_tries = 0
        self._stop_at = None
        self._rate = collections.deque(maxlen=3600)     # (t, Hz) once a second
        self._next_rate_t = self.now() + 1.0
        self._stop = False
        self._thread = threading.Thread(target=self._reader, name="redled-reader", daemon=True)
        self._thread.start()

    # ---- basics -------------------------------------------------------------
    def now(self):
        return time.perf_counter()

    def elapsed(self):
        return self.now() - self.t0

    def _event(self, kind, text, value=None, t=None):
        t = self.now() if t is None else t
        self.events.put(Event(t - self.t0, kind, text, value))

    def _log(self, t, event, value=""):
        rec = self.recorder
        if rec is not None:
            rec.write(t, event, value)

    def send(self, text):
        with self._wlock:
            if not self.connected:
                raise LinkError("not connected")
            self.ser.write((text + "\n").encode("ascii"))

    # ---- commands -----------------------------------------------------------
    def _set(self, key, value, cmd):
        with self._slock:
            self.want[key] = value
        self.send(cmd)

    def set_hz(self, hz):
        self._set("H", int(hz), P.cmd_hz(hz))

    def set_level(self, level):
        self._set("L", int(level), P.cmd_level(level))

    def set_centre(self, on):
        self._set("C", int(bool(on)), P.cmd_flag("C", on))

    def set_lock(self, on):
        self._set("K", int(bool(on)), P.cmd_flag("K", on))

    def set_display_hz(self, on):
        self.send(P.cmd_flag("M", on))

    def set_clock(self, hz):
        self._set("T", int(round(hz)), P.cmd_clock(int(round(hz))))

    def start(self, duration=None):
        """Start the flicker; with a duration (s) it stops by itself."""
        self._stop_at = self.now() + duration if duration else None
        self._set("S", 1, "S1")

    def stop(self):
        self._stop_at = None
        self._set("S", 0, "S0")

    def query(self):
        self.send("?")

    def factory_defaults(self):
        self.send("Z")

    def mark(self, text=""):
        """A marker from the user (button or key in the GUI)."""
        t = self.now()
        self._log(t, "marker", text)
        self._event("marker", "marker%s" % (": " + text if text else ""), text, t)

    def time_left(self):
        return None if self._stop_at is None else max(0.0, self._stop_at - self.now())

    # ---- recording --------------------------------------------------------
    def start_recording(self, folder, meta=None, prefix="redled"):
        self.stop_recording()
        m = {"port": self.port, "baud": self.baud, "firmware": self.firmware,
             "settings_at_start": {P.SETTING_NAMES.get(k, k): v for k, v in self.state.items()
                                   if k in P.SETTING_NAMES}}
        from . import __version__
        m["software"] = "redled %s" % __version__
        m.update(meta or {})
        rec = Recorder(folder, self.t0, m, prefix)
        rec.write(self.now(), "recording", "start")
        with self._slock:
            for k in ("H", "L", "C", "K", "S", "T", "M"):
                rec.write(self.now(), P.SETTING_NAMES[k], self.state.get(k, ""))
        self.recorder = rec
        self._event("info", "recording to %s" % rec.csv_path, rec.csv_path)
        return rec

    def stop_recording(self):
        rec, self.recorder = self.recorder, None
        if rec is not None:
            rec.write(self.now(), "recording", "stop")
            rec.close(summary=self.summary())
            self._event("info", "recording saved: %s" % rec.csv_path, rec.csv_path)
        return rec

    # ---- measurements -------------------------------------------------------
    def measured_hz(self, window=5.0, min_span=0.5):
        """Flicker frequency from the cycle numbers over the last `window` s."""
        with self._slock:
            pts = list(self._rises)
        if len(pts) < 3:
            return None
        t_end = pts[-1][0]
        sel = [p for p in pts if p[0] >= t_end - window]
        if len(sel) < 3 or sel[-1][0] - sel[0][0] < min_span:
            return None
        return (sel[-1][1] - sel[0][1]) / (sel[-1][0] - sel[0][0])

    def rate_history(self):
        with self._slock:
            return [(t - self.t0, f) for t, f in self._rate]

    def rises_since(self, t):
        with self._slock:
            return [p for p in self._rises if p[0] >= t]

    def summary(self):
        with self._slock:
            s = dict(self.stats)
            s["cycles"] = self.cycles
            s["board_dropped_lines"] = self.state.get("O", 0)
            return s

    # ---- reader thread ------------------------------------------------------
    def _reader(self):
        buf = b""
        first = True            # the first line may be the tail of one the speed probe cut off
        while not self._stop:
            try:
                data = self.ser.read(self.ser.in_waiting or 1)
            except Exception as e:          # serial.SerialException, OSError: unplugged
                self._lost_connection(e)
                return
            now = self.now()
            if data:
                buf += data
                while b"\n" in buf:
                    raw, buf = buf.split(b"\n", 1)
                    line = raw.decode("ascii", "replace").strip()
                    if line:
                        m = P.parse(line)
                        if first and m.kind == "garbled":
                            first = False
                            continue
                        first = False
                        self._handle(m, now)
                if len(buf) > 200:          # no newline for a long time: noise
                    self._handle(P.parse(buf[:60].decode("ascii", "replace")), now)
                    buf = b""
            try:
                self._supervise(now)
            except LinkError:
                pass
            except Exception as e:
                self._lost_connection(e)
                return

    def _lost_connection(self, err):
        self.connected = False
        self.error = str(err)
        t = self.now()
        self._log(t, "disconnected", str(err))
        self._event("disconnected", "connection lost: %s" % err)

    def _handle(self, m, t):
        k = m.kind
        if k == "rise":
            self._on_rise(m.value, t)
            self._log(t, "rise", m.value)
            return
        if k == "fall":
            self._log(t, "fall")
            return
        with self._slock:
            if k == "set":
                key, val = m.value
                self._log(t, P.SETTING_NAMES[key], val)
                old = self.state.get(key)
                self.state[key] = val
                if key in KEEP_KEYS and self._restore_at is None and self._verify_at is None:
                    self.want[key] = val          # the panel or the PC changed it: keep it
                if key == "S":
                    if val and not old:
                        self._new_run = True
                        self._run_started_t = t
                    if not val:
                        self._run_started_t = None
                        self._end_stall(t)
                self._event("state", "%s = %s" % (P.SETTING_NAMES[key], val), (key, val), t)
            elif k == "status":
                self._log(t, "status", m.raw)
                self.state.update(m.value)
                self._event("state", "status", m.value, t)
            elif k == "boot":
                self._on_boot(m.value, t)
            elif k == "version":
                self._log(t, "version", m.value)
                self.firmware = m.value
            elif k == "pulse":
                self._log(t, "pulse", m.value)
                self._event("pulse", "centre LED %s" % ("on" if m.value else "off"), m.value, t)
            elif k == "reject":
                self.stats["rejects"] += 1
                self._log(t, "reject", m.value)
                self._event("reject", "board rejected command %s" % m.value, m.value, t)
            else:
                self.stats["garbled"] += 1
                self._last_garble_t = t
                self._log(t, "garbled", repr(m.raw))
                self._event("garbled", "garbled line %r" % m.raw, m.raw, t)

    def _on_rise(self, n, t):
        with self._slock:
            if self._new_run or self._last_n is None:
                self._new_run = False
                self._rises.clear()
                self._run_cycle = 0
            else:
                gap = (n - self._last_n) % 65536
                if gap == 0:
                    return
                if n == 1 and gap > 1:            # the board restarted without us seeing why
                    self._rises.clear()
                    self._run_cycle = 0
                    self._log(t, "restart", "cycle numbering restarted")
                elif gap > 1:
                    lost = gap - 1
                    self.stats["lost"] += lost
                    self._run_cycle += lost
                    self._log(t, "lost", lost)
                    self._event("lost", "%d flicker marker(s) lost on the serial line" % lost, lost, t)
            self._run_cycle += 1
            self.cycles += 1
            self._last_n = n
            self._last_rise_t = t
            self._rises.append((t, self._run_cycle))
            self._end_stall(t)

    def _end_stall(self, t):
        if self._stalled_since is not None:
            d = t - self._stalled_since
            self._stalled_since = None
            self._log(t, "resume", "%.3f" % d)
            self._event("resume", "flicker markers back after %.2f s" % d, d, t)

    def _on_boot(self, cause, t):
        self._log(t, "boot", cause)
        self.stats["resets"] += 1
        self._new_run = True
        self._last_n = None
        self._run_started_t = t
        self._restore_at = t + 0.3
        self._verify_at = None
        self._restore_tries = 0
        names = {"P": "power", "B": "brown-out (supply dipped)", "E": "reset pin",
                 "W": "watchdog", "?": "unknown"}
        self._log(t, "reset", cause)
        self._event("reset", "BOARD RESET (cause: %s)" % names.get(cause, cause), cause, t)

    def _supervise(self, now):
        with self._slock:
            # stall: no rising edge for 2.5 periods while running
            hz = self.state.get("H") or 1
            limit = max(0.3, 2.5 / hz)
            ref = self._last_rise_t if self._last_rise_t is not None else self._run_started_t
            if (self.state.get("S") and ref is not None and self._stalled_since is None
                    and self._restore_at is None and now - ref > limit
                    and (self._run_started_t is None or now - self._run_started_t > limit)):
                self._stalled_since = ref
                self.stats["stalls"] += 1
                link = now - self._last_garble_t < limit + 1.0
                text = ("no readable flicker markers - serial data garbled (link problem)" if link
                        else "NO FLICKER - stimulus stalled")
                self._log(now, "stall", "link" if link else "stimulus")
                self._event("stall", text, "link" if link else "stimulus", now)

            # timed run
            if self._stop_at is not None and now >= self._stop_at:
                self._stop_at = None
                self.want["S"] = 0
                self._log(now, "timer", "run time over")
                self._event("info", "run time over - stimulus stopped", None, now)
                self.send("S0")

            # restore after a reset
            if self._restore_at is not None and now >= self._restore_at:
                self._restore_at = None
                self._apply_want()
                self._verify_at = now + 1.0
            if self._verify_at is not None and now >= self._verify_at:
                self._verify_at = None
                diff = self._differences()
                if not diff:
                    self._log(now, "restored", "ok")
                    self._event("restored", "settings restored and confirmed", None, now)
                elif self._restore_tries < 3:
                    self._restore_tries += 1
                    self._apply_want()
                    self._verify_at = now + 1.0
                else:
                    self._log(now, "restore_failed", ",".join(diff))
                    self._event("restore_failed", "could not restore %s" % ", ".join(diff), diff, now)

            # measured frequency, once a second
            if now >= self._next_rate_t:
                self._next_rate_t = now + 1.0
                f = self.measured_hz(window=2.0, min_span=1.5) if self.state.get("S") else None
                if f is not None and self._stalled_since is None:
                    self._rate.append((now, f))

    def _differences(self):
        return [k for k in KEEP_KEYS if self.state.get(k) != self.want.get(k)]

    def _apply_want(self):
        w = self.want
        for k in ("T", "H", "L", "C", "K", "S"):
            if self.state.get(k) != w.get(k):
                cmd = {"T": lambda v: P.cmd_clock(v), "H": lambda v: P.cmd_hz(v),
                       "L": lambda v: P.cmd_level(v)}.get(k, lambda v: P.cmd_flag(k, v))(w[k])
                self.send(cmd)
        self.send("?")

    # ---- shutdown -------------------------------------------------------------
    def close(self, unlock=False):
        if self.connected and unlock and self.state.get("K"):
            try:
                self.send("K0")
                time.sleep(0.1)
            except Exception:
                pass
        self.stop_recording()
        self._stop = True
        self._thread.join(timeout=1.0)
        try:
            self.ser.close()
        except Exception:
            pass
        self.connected = False
