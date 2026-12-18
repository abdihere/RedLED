"""Session recording: one CSV of events plus a JSON file with the session details.

CSV columns
  t_s        seconds since the session started (PC monotonic clock)
  wall_time  local date and time, ms resolution
  event      rise, fall, pulse, hz, level, centre, lock, running, clock, hz_display,
             boot, reset, stall, resume, lost, garbled, reject, restored, marker, note, ...
  value      cycle number for rise; the new value for settings; text for markers

Markers are timestamped by the PC when the line arrives (USB latency: about
1-2 ms on Linux, up to 16 ms with some Windows drivers), so they are good for
event logging and for excluding interrupted epochs, not for sample-accurate
phase locking. The cycle numbers let you count stimulus cycles exactly.
"""
import csv
import io
import json
import os
import threading
import time
from datetime import datetime


def session_name(prefix="redled", when=None):
    when = when or datetime.now()
    return "%s_%s" % (prefix, when.strftime("%Y%m%d_%H%M%S"))


class Recorder(object):
    def __init__(self, folder, t0, meta=None, prefix="redled"):
        if not os.path.isdir(folder):
            os.makedirs(folder)
        self.t0 = t0
        name = session_name(prefix)
        self.csv_path = os.path.join(folder, name + ".csv")
        self.json_path = os.path.join(folder, name + ".json")
        n = 1
        while os.path.exists(self.csv_path):        # two sessions in the same second
            n += 1
            self.csv_path = os.path.join(folder, "%s_%d.csv" % (name, n))
            self.json_path = os.path.join(folder, "%s_%d.json" % (name, n))
        self._lock = threading.Lock()
        self._f = io.open(self.csv_path, "w", newline="", encoding="utf-8")
        self._w = csv.writer(self._f)
        self._w.writerow(["t_s", "wall_time", "event", "value"])
        self._f.flush()
        self._last_flush = time.monotonic()
        self.rows = 0
        self.meta = dict(meta or {})
        self.meta.setdefault("started", datetime.now().isoformat(timespec="seconds"))
        self.meta["csv"] = os.path.basename(self.csv_path)
        self._write_meta()

    def write(self, t, event, value=""):
        with self._lock:
            if self._f is None:
                return
            self._w.writerow(["%.4f" % (t - self.t0),
                              datetime.now().isoformat(timespec="milliseconds"), event, value])
            self.rows += 1
            now = time.monotonic()
            if event not in ("rise", "fall") or now - self._last_flush > 0.25:
                self._f.flush()
                self._last_flush = now

    def update_meta(self, **items):
        with self._lock:
            self.meta.update(items)
            self._write_meta()

    def _write_meta(self):
        tmp = self.json_path + ".tmp"
        with io.open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.meta, f, indent=2, sort_keys=True)
        os.replace(tmp, self.json_path)

    def close(self, **summary):
        with self._lock:
            if self._f is None:
                return
            self._f.close()
            self._f = None
            self.meta.update(summary)
            self.meta["stopped"] = datetime.now().isoformat(timespec="seconds")
            self.meta["rows"] = self.rows
            self._write_meta()
