"""RedLED Control - the desktop GUI (Tkinter; Windows 7+ and Linux)."""
import json
import os
import queue
import sys
import threading
import time

try:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
except ImportError:                         # Linux: Tk is a separate system package
    sys.exit("This Python has no tkinter. Install it from your system's packages, then start again:\n"
             "  Debian / Ubuntu:  sudo apt install python3-tk\n"
             "  Fedora:           sudo dnf install python3-tkinter\n"
             "  Arch:             sudo pacman -S tk\n"
             "The virtual environment does not need to be recreated.")

from . import __version__
from . import protocol as P
from .board import connect
from .calibrate import Cancelled, describe, measure
from .link import LinkError, likely_board, list_ports
from .sim import SIM_PORT

APP = "RedLED Control"
SIM_LABEL = "SIM  (simulated board, no hardware)"
GREEN, RED, GREY, AMBER, BLUE = "#2e7d32", "#c62828", "#757575", "#ef6c00", "#1565c0"
ALARMS = ("reset", "stall", "lost", "restore_failed", "disconnected")


# ---- small helpers --------------------------------------------------------
def config_path():
    base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "redled", "settings.json")


def load_config():
    try:
        with open(config_path()) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_config(cfg):
    try:
        os.makedirs(os.path.dirname(config_path()), exist_ok=True)
        with open(config_path(), "w") as f:
            json.dump(cfg, f, indent=2)
    except OSError:
        pass


def default_log_folder():
    docs = os.path.join(os.path.expanduser("~"), "Documents")
    return os.path.join(docs if os.path.isdir(docs) else os.path.expanduser("~"), "redled")


def hms(seconds):
    seconds = int(round(seconds))
    h, rest = divmod(seconds, 3600)
    m, s = divmod(rest, 60)
    return "%d:%02d:%02d" % (h, m, s) if h else "%d:%02d" % (m, s)


def open_folder(path):
    if sys.platform.startswith("win"):
        os.startfile(path)                              # noqa: S606 (user's own folder)
    else:
        import subprocess
        subprocess.Popen(["xdg-open", path])


# ---- the chart -------------------------------------------------------------
class RateChart(tk.Canvas):
    """Measured flicker frequency over the last minutes, with the set value."""
    SPAN = 300.0

    def __init__(self, master, **kw):
        tk.Canvas.__init__(self, master, height=115, background="white",
                           highlightthickness=1, highlightbackground="#cccccc", **kw)
        self.bind("<Configure>", lambda e: self.draw(self._last[0], self._last[1], self._last[2]))
        self._last = ([], None, 0.0)

    def draw(self, points, set_hz, now):
        self._last = (points, set_hz, now)
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 50 or h < 50:
            return
        left, right, top, bottom = 52, 10, 10, 22
        pw, ph = w - left - right, h - top - bottom
        pts = [(t, f) for t, f in points if t >= now - self.SPAN]
        vals = [f for _, f in pts] + ([set_hz] if set_hz else [])
        if not vals:
            self.create_text(w / 2, h / 2, text="measured frequency appears here while the stimulus runs",
                             fill=GREY)
            return
        lo, hi = min(vals), max(vals)
        pad = max(0.05, (hi - lo) * 0.25)
        if set_hz:
            pad = max(pad, set_hz * 0.002)
        lo, hi = lo - pad, hi + pad

        def x(t):
            return left + pw * (1 - (now - t) / self.SPAN)

        def y(f):
            return top + ph * (hi - f) / (hi - lo)

        self.create_rectangle(left, top, left + pw, top + ph, outline="#dddddd")
        labels = [lo + pad * 0.4, hi - pad * 0.4] + ([set_hz] if set_hz else [])
        for f in labels:
            self.create_text(left - 4, y(f), text="%.3f" % f, anchor="e", font=("TkDefaultFont", 8),
                             fill=GREEN if f == set_hz else "black")
        for m in range(0, int(self.SPAN) + 1, 60):
            xx = x(now - m)
            self.create_line(xx, top + ph, xx, top + ph + 3, fill=GREY)
            self.create_text(xx, top + ph + 12, text="-%d min" % (m // 60) if m else "now",
                             font=("TkDefaultFont", 8), fill=GREY)
        if set_hz:
            self.create_line(left, y(set_hz), left + pw, y(set_hz), fill=GREEN, dash=(4, 3))
        if len(pts) >= 2:
            coords = []
            for t, f in pts:
                coords += [x(t), y(f)]
            self.create_line(*coords, fill=BLUE, width=2)
        elif pts:
            self.create_oval(x(pts[0][0]) - 2, y(pts[0][1]) - 2, x(pts[0][0]) + 2, y(pts[0][1]) + 2, fill=BLUE)


# ---- calibration dialog ---------------------------------------------------
class CalibrationDialog(tk.Toplevel):
    def __init__(self, app):
        tk.Toplevel.__init__(self, app.root)
        self.app = app
        self.title("Calibrate the board clock")
        self.transient(app.root)
        self.resizable(False, False)
        self.result = None
        self._cancel = False
        self._q = queue.Queue()
        f = ttk.Frame(self, padding=14)
        f.pack(fill="both", expand=True)
        ttk.Label(f, wraplength=430, justify="left", text=(
            "The board's oscillator is only accurate to a few percent. This measures the flicker "
            "against the PC clock and stores the chip's real clock on the board, so every "
            "frequency is exact (about 0.01 %).\n\n"
            "Let the board warm up for 10 minutes first. The stimulus must run during the "
            "measurement; it is started at the current frequency if it is stopped.")).grid(
            row=0, column=0, columnspan=3, sticky="w")
        row = ttk.Frame(f)
        row.grid(row=1, column=0, columnspan=3, sticky="w", pady=(12, 0))
        ttk.Label(row, text="Measure for").pack(side="left")
        self.secs = tk.IntVar(value=60)
        ttk.Spinbox(row, from_=10, to=600, increment=10, width=6, textvariable=self.secs).pack(
            side="left", padx=6)
        ttk.Label(row, text="seconds").pack(side="left")
        self.bar = ttk.Progressbar(f, length=430, maximum=1.0)
        self.bar.grid(row=2, column=0, columnspan=3, pady=10, sticky="ew")
        self.msg = ttk.Label(f, text="", wraplength=430, justify="left")
        self.msg.grid(row=3, column=0, columnspan=3, sticky="w")
        b = ttk.Frame(f)
        b.grid(row=4, column=0, columnspan=3, sticky="e", pady=(12, 0))
        self.go = ttk.Button(b, text="Start measuring", command=self.start)
        self.go.pack(side="left", padx=4)
        self.store = ttk.Button(b, text="Store on board", command=self.store_result, state="disabled")
        self.store.pack(side="left", padx=4)
        ttk.Button(b, text="Close", command=self.close).pack(side="left", padx=4)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.update_idletasks()
        x = app.root.winfo_rootx() + (app.root.winfo_width() - self.winfo_reqwidth()) // 2
        y = app.root.winfo_rooty() + 80
        self.geometry("+%d+%d" % (max(0, x), max(0, y)))
        self.after(100, self.poll)

    def start(self):
        board = self.app.board
        if not board or not board.connected:
            return
        self.go.configure(state="disabled")
        self.store.configure(state="disabled")
        self.msg.configure(text="measuring ...", foreground="")
        if not board.state.get("S"):
            board.start()
            time.sleep(0.3)
        secs = max(10, int(self.secs.get()))

        def work():
            try:
                r = measure(board, secs, progress=lambda p: self._q.put(("p", p)),
                            cancelled=lambda: self._cancel)
                self._q.put(("ok", r))
            except Cancelled:
                self._q.put(("err", "cancelled"))
            except Exception as e:
                self._q.put(("err", str(e)))
        threading.Thread(target=work, daemon=True).start()

    def poll(self):
        try:
            while True:
                kind, v = self._q.get_nowait()
                if kind == "p":
                    self.bar["value"] = v
                elif kind == "ok":
                    self.result = v
                    self.bar["value"] = 1.0
                    self.go.configure(state="normal")
                    small = abs(v["error_ppm"]) < 20
                    self.msg.configure(text=describe(v) + (
                        "\n\nThe stored clock is already within 20 ppm." if small else
                        "\n\nPress 'Store on board' to use the measured clock."))
                    if not small:
                        self.store.configure(state="normal")
                else:
                    self.go.configure(state="normal")
                    self.msg.configure(text="Measurement failed: %s" % v, foreground=RED)
        except queue.Empty:
            pass
        if self.winfo_exists():
            self.after(100, self.poll)

    def store_result(self):
        if self.result and self.app.board:
            self.app.board.set_clock(self.result["clock"])
            self.app.log("clock calibrated: %.0f Hz (%+.0f ppm)" % (self.result["clock"],
                                                                   self.result["error_ppm"]))
            self.store.configure(state="disabled")
            self.msg.configure(text=self.msg.cget("text") + "\n\nStored.")

    def close(self):
        self._cancel = True
        self.destroy()


# ---- main window ------------------------------------------------------------
class App(object):
    def __init__(self, root):
        self.root = root
        self.board = None
        self.cfg = load_config()
        self._connect_q = queue.Queue()
        self._connecting = False
        self._alarm_count = 0
        self._last_chart = 0.0

        root.title(APP)
        root.minsize(900, 600)
        try:
            from .icon import ICON_PNG
            self._icon = tk.PhotoImage(data=ICON_PNG)
            root.iconphoto(True, self._icon)
        except tk.TclError:
            pass
        self._styles()
        self._menu()
        self._build()
        self.refresh_ports()
        self._set_connected(False)
        root.protocol("WM_DELETE_WINDOW", self.quit)
        root.bind("<F2>", lambda e: self.add_marker())
        root.after(100, self.poll)

    # ---- look -------------------------------------------------------------
    def _styles(self):
        st = ttk.Style()
        if "vista" in st.theme_names() and sys.platform.startswith("win"):
            st.theme_use("vista")
        elif "clam" in st.theme_names():
            st.theme_use("clam")
        st.configure("Big.TLabel", font=("TkDefaultFont", 24, "bold"))
        st.configure("State.TLabel", font=("TkDefaultFont", 16, "bold"))
        st.configure("Head.TLabel", font=("TkDefaultFont", 10, "bold"))
        st.configure("Big.TButton", font=("TkDefaultFont", 11, "bold"), padding=(10, 6))
        st.configure("Alarm.TLabel", background=RED, foreground="white",
                     font=("TkDefaultFont", 11, "bold"), padding=6)

    def _menu(self):
        m = tk.Menu(self.root)
        f = tk.Menu(m, tearoff=False)
        f.add_command(label="Open recordings folder", command=self.open_logs)
        f.add_separator()
        f.add_command(label="Quit", command=self.quit)
        m.add_cascade(label="File", menu=f)
        b = tk.Menu(m, tearoff=False)
        b.add_command(label="Calibrate clock...", command=self.calibrate)
        b.add_command(label="Read status", command=lambda: self.board and self.board.query())
        b.add_command(label="Factory defaults...", command=self.defaults)
        m.add_cascade(label="Board", menu=b)
        h = tk.Menu(m, tearoff=False)
        h.add_command(label="About", command=self.about)
        m.add_cascade(label="Help", menu=h)
        self.root.config(menu=m)
        self.board_menu = b

    def _build(self):
        r = self.root
        outer = ttk.Frame(r, padding=10)
        outer.pack(fill="both", expand=True)
        outer.columnconfigure(1, weight=1)
        outer.rowconfigure(2, weight=1)

        # connection bar
        bar = ttk.Frame(outer)
        bar.grid(row=0, column=0, columnspan=2, sticky="ew")
        ttk.Label(bar, text="Port").pack(side="left")
        self.port_var = tk.StringVar()
        self.port_box = ttk.Combobox(bar, textvariable=self.port_var, width=36)
        self.port_box.pack(side="left", padx=6)
        ttk.Button(bar, text="Refresh", command=self.refresh_ports).pack(side="left")
        self.conn_btn = ttk.Button(bar, text="Connect", command=self.toggle_connect, width=12)
        self.conn_btn.pack(side="left", padx=6)
        self.conn_label = ttk.Label(bar, text="", foreground=GREY)
        self.conn_label.pack(side="left", padx=6)

        self.alarm = ttk.Frame(outer)
        self.alarm_text = ttk.Label(self.alarm, style="Alarm.TLabel", text="")
        self.alarm_text.pack(side="left", fill="x", expand=True)
        ttk.Button(self.alarm, text="Acknowledge", command=self.ack_alarm).pack(side="left", padx=6)

        # stimulus panel
        sp = ttk.LabelFrame(outer, text="Stimulus", padding=10)
        sp.grid(row=2, column=0, sticky="nsew", padx=(0, 10), pady=(8, 0))
        self.state_label = ttk.Label(sp, text="-", style="State.TLabel", width=12)
        self.state_label.grid(row=0, column=0, columnspan=3, sticky="w")
        bt = ttk.Frame(sp)
        bt.grid(row=1, column=0, columnspan=3, sticky="w", pady=(6, 4))
        self.start_btn = ttk.Button(bt, text="Start", style="Big.TButton", command=self.start)
        self.start_btn.pack(side="left")
        self.stop_btn = ttk.Button(bt, text="Stop", style="Big.TButton", command=self.stop)
        self.stop_btn.pack(side="left", padx=8)
        self.timed = tk.BooleanVar(value=bool(self.cfg.get("timed", False)))
        self.minutes = tk.StringVar(value=str(self.cfg.get("minutes", 30)))
        tr = ttk.Frame(sp)
        tr.grid(row=2, column=0, columnspan=3, sticky="w")
        self.timed_chk = ttk.Checkbutton(tr, text="Stop after", variable=self.timed)
        self.timed_chk.pack(side="left")
        self.min_spin = ttk.Spinbox(tr, from_=1, to=1440, width=6, textvariable=self.minutes)
        self.min_spin.pack(side="left", padx=4)
        ttk.Label(tr, text="min").pack(side="left")
        self.left_label = ttk.Label(sp, text="", foreground=AMBER)
        self.left_label.grid(row=3, column=0, columnspan=3, sticky="w")

        ttk.Separator(sp).grid(row=4, column=0, columnspan=3, sticky="ew", pady=10)
        ttk.Label(sp, text="Frequency").grid(row=5, column=0, sticky="w")
        self.hz_var = tk.StringVar(value="40")
        self.hz_spin = ttk.Spinbox(sp, from_=P.HZ_MIN, to=P.HZ_MAX, width=6, textvariable=self.hz_var,
                                   command=self.apply_hz)
        self.hz_spin.grid(row=5, column=1, sticky="w", padx=6)
        self.hz_spin.bind("<Return>", lambda e: self.apply_hz())
        self.hz_spin.bind("<FocusOut>", lambda e: self.apply_hz())
        ttk.Label(sp, text="Hz  (%d-%d)" % (P.HZ_MIN, P.HZ_MAX)).grid(row=5, column=2, sticky="w")

        ttk.Label(sp, text="Brightness").grid(row=6, column=0, sticky="w", pady=(8, 0))
        self.level_var = tk.DoubleVar(value=25)
        self.level_scale = ttk.Scale(sp, from_=P.LEVEL_MIN, to=P.LEVEL_MAX, orient="horizontal",
                                     length=170, variable=self.level_var, command=self._level_moved)
        self.level_scale.grid(row=6, column=1, sticky="w", padx=6, pady=(8, 0))
        self.level_scale.bind("<ButtonRelease-1>", lambda e: self.apply_level())
        self.level_scale.bind("<KeyRelease>", lambda e: self.apply_level())
        self.level_label = ttk.Label(sp, text="", width=10)
        self.level_label.grid(row=6, column=2, sticky="w", pady=(8, 0))

        self.centre_var = tk.BooleanVar()
        self.centre_chk = ttk.Checkbutton(sp, text="Centre-LED sequence (5-9 s random)",
                                          variable=self.centre_var, command=self.apply_centre)
        self.centre_chk.grid(row=7, column=0, columnspan=3, sticky="w", pady=(10, 0))
        self.lock_var = tk.BooleanVar()
        self.lock_chk = ttk.Checkbutton(sp, text="Lock the front panel (knob and buttons)",
                                        variable=self.lock_var, command=self.apply_lock)
        self.lock_chk.grid(row=8, column=0, columnspan=3, sticky="w", pady=(4, 0))
        ttk.Label(sp, foreground=GREY, wraplength=300, justify="left", text=(
            "Front panel: hold MODE 1.5 s to start/stop. "
            "Hold MODE + CENTRE 3 s to unlock a locked panel.")).grid(
            row=9, column=0, columnspan=3, sticky="w", pady=(10, 0))

        # monitor panel
        mp = ttk.LabelFrame(outer, text="Monitor", padding=10)
        mp.grid(row=2, column=1, sticky="nsew", pady=(8, 0))
        mp.columnconfigure(0, weight=1)
        top = ttk.Frame(mp)
        top.grid(row=0, column=0, sticky="ew")
        ttk.Label(top, text="Measured", style="Head.TLabel").grid(row=0, column=0, sticky="w")
        self.meas_label = ttk.Label(top, text="-", style="Big.TLabel", width=11)
        self.meas_label.grid(row=1, column=0, sticky="w")
        grid = ttk.Frame(top)
        grid.grid(row=0, column=1, rowspan=2, sticky="e", padx=(20, 0))
        top.columnconfigure(1, weight=1)
        self.info = {}
        items = [("cycles", "Cycles"), ("resets", "Resets"), ("stalls", "Stalls"),
                 ("lost", "Lost markers"), ("garbled", "Garbled lines")]
        for i, (k, label) in enumerate(items):
            ttk.Label(grid, text=label + ":").grid(row=i % 3, column=(i // 3) * 2, sticky="e", padx=(12, 2))
            v = ttk.Label(grid, text="-")
            v.grid(row=i % 3, column=(i // 3) * 2 + 1, sticky="w")
            self.info[k] = v
        self.clock_label = ttk.Label(mp, text="", wraplength=520)
        self.clock_label.grid(row=1, column=0, sticky="w", pady=(6, 0))
        self.chart = RateChart(mp)
        self.chart.grid(row=2, column=0, sticky="nsew", pady=(6, 6))
        ttk.Label(mp, text="Events", style="Head.TLabel").grid(row=3, column=0, sticky="w")
        lf = ttk.Frame(mp)
        lf.grid(row=4, column=0, sticky="nsew")
        mp.rowconfigure(4, weight=1)
        lf.columnconfigure(0, weight=1)
        lf.rowconfigure(0, weight=1)
        self.log_text = tk.Text(lf, height=5, wrap="word", state="disabled", font=("TkFixedFont", 9),
                                relief="flat", background="#fafafa")
        self.log_text.grid(row=0, column=0, sticky="nsew")
        sb = ttk.Scrollbar(lf, command=self.log_text.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.log_text.configure(yscrollcommand=sb.set)
        self.log_text.tag_configure("alarm", foreground=RED)
        self.log_text.tag_configure("marker", foreground=BLUE)
        self.log_text.tag_configure("ok", foreground=GREEN)

        # recording
        rp = ttk.LabelFrame(outer, text="Recording", padding=10)
        rp.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        rp.columnconfigure(1, weight=1)
        ttk.Label(rp, text="Folder").grid(row=0, column=0, sticky="w")
        self.folder_var = tk.StringVar(value=self.cfg.get("folder", default_log_folder()))
        ttk.Entry(rp, textvariable=self.folder_var).grid(row=0, column=1, sticky="ew", padx=6)
        ttk.Button(rp, text="Browse...", command=self.browse).grid(row=0, column=2)
        self.rec_btn = ttk.Button(rp, text="Start recording", command=self.toggle_recording, width=16)
        self.rec_btn.grid(row=0, column=3, padx=(10, 0))
        meta = ttk.Frame(rp)
        meta.grid(row=1, column=0, columnspan=4, sticky="ew", pady=(6, 0))
        meta.columnconfigure(3, weight=1)
        ttk.Label(meta, text="Subject").grid(row=0, column=0, sticky="w")
        self.subject_var = tk.StringVar(value=self.cfg.get("subject", ""))
        ttk.Entry(meta, textvariable=self.subject_var, width=14).grid(row=0, column=1, padx=6)
        ttk.Label(meta, text="Note").grid(row=0, column=2, sticky="w")
        self.note_var = tk.StringVar()
        ttk.Entry(meta, textvariable=self.note_var).grid(row=0, column=3, sticky="ew", padx=6)
        mk = ttk.Frame(rp)
        mk.grid(row=2, column=0, columnspan=4, sticky="ew", pady=(6, 0))
        mk.columnconfigure(1, weight=1)
        ttk.Label(mk, text="Marker").grid(row=0, column=0, sticky="w")
        self.marker_var = tk.StringVar()
        me = ttk.Entry(mk, textvariable=self.marker_var)
        me.grid(row=0, column=1, sticky="ew", padx=6)
        me.bind("<Return>", lambda e: self.add_marker())
        self.mark_btn = ttk.Button(mk, text="Add marker  (F2)", command=self.add_marker)
        self.mark_btn.grid(row=0, column=2)
        self.rec_label = ttk.Label(rp, text="not recording", foreground=GREY)
        self.rec_label.grid(row=3, column=0, columnspan=4, sticky="w", pady=(6, 0))

        self.controls = [self.start_btn, self.stop_btn, self.hz_spin, self.level_scale, self.centre_chk,
                         self.lock_chk, self.rec_btn, self.mark_btn, self.timed_chk, self.min_spin]

    # ---- connection -----------------------------------------------------------
    def refresh_ports(self):
        ports = list_ports()
        items = ["%s  -  %s" % (d, desc) if desc else d for d, desc in ports] + [SIM_LABEL]
        self.port_box["values"] = items
        last = self.cfg.get("port")
        pick = None
        for item, (d, desc) in zip(items, ports):
            if d == last:
                pick = item
        if pick is None:
            for item, (d, desc) in zip(items, ports):
                if likely_board(desc):
                    pick = item
                    break
        self.port_var.set(pick or (items[0] if ports else SIM_LABEL))

    def _port_name(self):
        v = self.port_var.get().strip()
        if v == SIM_LABEL:
            return SIM_PORT
        return v.split("  -  ")[0].strip()

    def toggle_connect(self):
        if self.board:
            self.disconnect()
        elif not self._connecting:
            port = self._port_name()
            if not port:
                return
            self._connecting = True
            self.conn_btn.configure(state="disabled")
            self.conn_label.configure(text="connecting to %s ..." % port, foreground=AMBER)
            self.log("connecting to %s" % port)

            def work():
                try:
                    b = connect(port, "auto", report=lambda t: self._connect_q.put(("msg", t)))
                    self._connect_q.put(("ok", b))
                except (LinkError, OSError, ValueError) as e:
                    self._connect_q.put(("err", str(e)))
                except Exception as e:                 # e.g. serial.SerialException
                    self._connect_q.put(("err", "%s: %s" % (type(e).__name__, e)))
            threading.Thread(target=work, daemon=True).start()

    def _connected(self, board):
        self.board = board
        self.cfg["port"] = board.port
        save_config(self.cfg)
        self.log("connected: %s, %d baud, firmware %d" % (board.port, board.baud, board.firmware), "ok")
        self._set_connected(True)
        self._load_state()

    def disconnect(self):
        b, self.board = self.board, None
        if b:
            rec = b.recorder
            b.close(unlock=False)
            if rec:
                self.log("recording saved: %s" % rec.csv_path, "ok")
            self.log("disconnected")
        self._set_connected(False)

    def _set_connected(self, on):
        for w in self.controls:
            try:
                w.configure(state="normal" if on else "disabled")
            except tk.TclError:
                pass
        self.board_menu.entryconfigure(0, state="normal" if on else "disabled")
        self.board_menu.entryconfigure(1, state="normal" if on else "disabled")
        self.board_menu.entryconfigure(2, state="normal" if on else "disabled")
        self.conn_btn.configure(text="Disconnect" if on else "Connect", state="normal")
        self.port_box.configure(state="disabled" if on else "normal")
        if on:
            b = self.board
            self.conn_label.configure(text="%s  |  %d baud  |  firmware %d" % (b.port, b.baud, b.firmware),
                                      foreground=GREEN)
        else:
            self.conn_label.configure(text="not connected", foreground=GREY)
            self.state_label.configure(text="-", foreground=GREY)
            self.meas_label.configure(text="-")
            self.clock_label.configure(text="")
            self.rec_label.configure(text="not recording", foreground=GREY)
            self.rec_btn.configure(text="Start recording")
            self.left_label.configure(text="")

    def _load_state(self):
        s = self.board.state
        self.hz_var.set(str(s.get("H", 40)))
        self.level_var.set(s.get("L", 25))
        self._level_moved(None)
        self.centre_var.set(bool(s.get("C")))
        self.lock_var.set(bool(s.get("K")))

    # ---- actions ------------------------------------------------------------------
    def _guard(self, fn):
        if not self.board or not self.board.connected:
            return
        try:
            fn()
        except (LinkError, OSError, ValueError) as e:
            self.log("not sent: %s" % e, "alarm")

    def start(self):
        dur = None
        if self.timed.get():
            try:
                dur = float(self.minutes.get()) * 60
            except ValueError:
                messagebox.showerror(APP, "The run time must be a number of minutes.")
                return
        self.cfg["timed"], self.cfg["minutes"] = self.timed.get(), self.minutes.get()
        self._guard(lambda: self.board.start(dur))
        self.log("start" + (" for %s min" % self.minutes.get() if dur else ""))

    def stop(self):
        self._guard(self.board.stop)
        self.log("stop")

    def apply_hz(self):
        if not self.board:
            return
        try:
            hz = int(float(self.hz_var.get()))
        except ValueError:
            hz = -1
        if not P.HZ_MIN <= hz <= P.HZ_MAX:
            self.hz_var.set(str(self.board.state.get("H", 40)))
            return
        if hz != self.board.state.get("H"):
            self._guard(lambda: self.board.set_hz(hz))

    def _level_moved(self, _value):
        lv = int(round(float(self.level_var.get())))
        self.level_label.configure(text="%d %%" % P.level_to_percent(lv))

    def apply_level(self):
        lv = int(round(float(self.level_var.get())))
        if self.board and lv != self.board.state.get("L"):
            self._guard(lambda: self.board.set_level(lv))

    def apply_centre(self):
        self._guard(lambda: self.board.set_centre(self.centre_var.get()))

    def apply_lock(self):
        self._guard(lambda: self.board.set_lock(self.lock_var.get()))

    def toggle_recording(self):
        b = self.board
        if not b:
            return
        if b.recorder:
            rec = b.stop_recording()
            self.rec_btn.configure(text="Start recording")
            self.rec_label.configure(text="saved: %s" % rec.csv_path, foreground=GREY)
            return
        folder = self.folder_var.get().strip() or default_log_folder()
        meta = {"subject": self.subject_var.get().strip(), "note": self.note_var.get().strip()}
        try:
            rec = b.start_recording(folder, meta)
        except OSError as e:
            messagebox.showerror(APP, "Cannot write to %s:\n%s" % (folder, e))
            return
        self.cfg["folder"], self.cfg["subject"] = folder, meta["subject"]
        save_config(self.cfg)
        self.rec_btn.configure(text="Stop recording")
        self.rec_label.configure(text="recording: %s" % rec.csv_path, foreground=RED)

    def add_marker(self):
        if self.board and self.board.connected:
            text = self.marker_var.get().strip()
            self.board.mark(text)
            self.marker_var.set("")

    def browse(self):
        d = filedialog.askdirectory(initialdir=self.folder_var.get() or default_log_folder())
        if d:
            self.folder_var.set(d)

    def open_logs(self):
        d = self.folder_var.get() or default_log_folder()
        if not os.path.isdir(d):
            os.makedirs(d)
        open_folder(d)

    def calibrate(self):
        if self.board:
            CalibrationDialog(self)

    def defaults(self):
        if self.board and messagebox.askyesno(APP, "Reset the board to its defaults "
                                              "(40 Hz, brightness 50 %, panel unlocked, running)?\n"
                                              "The clock calibration is kept."):
            self._guard(self.board.factory_defaults)

    def about(self):
        messagebox.showinfo(APP, "%s %s\nfor the redled stimulator, firmware 6\n\n"
                                 "Settings: %s" % (APP, __version__, config_path()))

    # ---- alarms and log ------------------------------------------------------------
    def log(self, text, tag=None, t=None):
        stamp = time.strftime("%H:%M:%S")
        self.log_text.configure(state="normal")
        self.log_text.insert("end", "%s  %s\n" % (stamp, text), tag or ())
        self.log_text.see("end")
        lines = int(self.log_text.index("end-1c").split(".")[0])
        if lines > 2000:
            self.log_text.delete("1.0", "%d.0" % (lines - 2000))
        self.log_text.configure(state="disabled")

    def raise_alarm(self, text):
        self._alarm_count += 1
        more = "  (+%d more)" % (self._alarm_count - 1) if self._alarm_count > 1 else ""
        self.alarm_text.configure(text="%s  %s%s" % (time.strftime("%H:%M:%S"), text, more))
        self.alarm.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        self.root.bell()

    def ack_alarm(self):
        self._alarm_count = 0
        self.alarm.grid_forget()

    # ---- periodic update ---------------------------------------------------------------
    def poll(self):
        try:
            self._poll()
        finally:
            self.root.after(100, self.poll)

    def _poll(self):
        while True:
            try:
                kind, v = self._connect_q.get_nowait()
            except queue.Empty:
                break
            if kind == "msg":
                self.log(v)
            elif kind == "ok":
                self._connecting = False
                self._connected(v)
            else:
                self._connecting = False
                self.conn_btn.configure(state="normal")
                self.conn_label.configure(text="not connected", foreground=GREY)
                self.log(v, "alarm")
                messagebox.showerror(APP, v)

        b = self.board
        if not b:
            return
        while True:
            try:
                e = b.events.get_nowait()
            except queue.Empty:
                break
            if e.kind == "state":
                if e.text != "status":
                    key, val = e.value
                    if key in "HLCK":
                        self._load_state_key(key, val)
                    if key not in ("T",):
                        self.log(e.text)
                    else:
                        self.log("board clock set to %d Hz" % val)
                else:
                    self._load_state()
            elif e.kind in ALARMS:
                self.log(e.text, "alarm")
                self.raise_alarm(e.text)
            elif e.kind == "marker":
                self.log(e.text, "marker")
            elif e.kind in ("restored",):
                self.log(e.text, "ok")
            elif e.kind in ("garbled", "pulse"):
                pass
            else:
                self.log(e.text)

        if not b.connected:
            self.disconnect()
            return

        s = b.state
        running = bool(s.get("S"))
        self.state_label.configure(text="RUNNING" if running else "STOPPED",
                                   foreground=GREEN if running else GREY)
        f = b.measured_hz(window=3.0) if running else None
        self.meas_label.configure(text="%.3f Hz" % f if f else ("-" if running else "off"))
        left = b.time_left()
        self.left_label.configure(text="stops in %s" % hms(left) if left is not None and running else "")
        st = b.stats
        self.info["cycles"].configure(text=str(b.cycles))
        for k in ("resets", "stalls", "lost", "garbled"):
            self.info[k].configure(text=str(st[k]), foreground=RED if st[k] and k != "garbled" else "")
        clk = s.get("T", P.NOMINAL_CLOCK)
        if clk == P.NOMINAL_CLOCK:
            self.clock_label.configure(text="Clock not calibrated: Hz may be a few % off "
                                            "(Board > Calibrate clock)", foreground=AMBER)
        else:
            self.clock_label.configure(text="Board clock calibrated: %.6f MHz" % (clk / 1e6), foreground=GREY)
        if b.recorder:
            self.rec_label.configure(text="recording: %s   (%d rows)" % (b.recorder.csv_path, b.recorder.rows))
        now = time.monotonic()
        if now - self._last_chart > 1.0:
            self._last_chart = now
            self.chart.draw(b.rate_history(), s.get("H") if running else None, b.elapsed())

    def _load_state_key(self, key, val):
        if key == "H" and self.root.focus_get() is not self.hz_spin:
            self.hz_var.set(str(val))
        elif key == "L":
            self.level_var.set(val)
            self._level_moved(None)
        elif key == "C":
            self.centre_var.set(bool(val))
        elif key == "K":
            self.lock_var.set(bool(val))

    # ---- quit -------------------------------------------------------------------------
    def quit(self):
        b = self.board
        if b and b.connected and b.state.get("S"):
            ans = messagebox.askyesnocancel(
                APP, "The stimulus is running.\n\nStop it before closing?\n"
                     "(No = leave it running on the board.)")
            if ans is None:
                return
            if ans:
                try:
                    b.stop()
                    time.sleep(0.2)
                except LinkError:
                    pass
        self.cfg["folder"] = self.folder_var.get()
        self.cfg["subject"] = self.subject_var.get()
        save_config(self.cfg)
        self.disconnect()
        self.root.destroy()


def _dpi_aware():
    if sys.platform.startswith("win"):
        try:
            import ctypes
            try:
                ctypes.windll.shcore.SetProcessDpiAwareness(1)      # Windows 8.1+
            except (AttributeError, OSError):
                ctypes.windll.user32.SetProcessDPIAware()           # Windows 7
        except Exception:
            pass


def main():
    _dpi_aware()
    root = tk.Tk()
    App(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
