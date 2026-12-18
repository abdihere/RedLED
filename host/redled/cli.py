"""redled-cli - command-line control of the redled stimulator.

  redled-cli --list
  redled-cli COM3 --hz 40 --level 25 --lock on --start --log data/
  redled-cli /dev/ttyUSB0 --start --minutes 60 --log data/ --subject M12
  redled-cli SIM --start                       # simulated board, no hardware
  redled-cli COM3 --calibrate 60               # measure and store the chip clock

While running, type commands:
  hz N | level N | centre on/off | lock on/off | start [minutes] | stop
  mark [text] | status | calibrate [seconds] | quit
"""
import argparse
import os
import sys
import threading
import time

from . import __version__
from . import protocol as P
from .board import connect
from .calibrate import Cancelled, describe, measure
from .link import LinkError, list_ports


def onoff(s):
    v = s.lower()
    if v in ("on", "1", "yes", "true"):
        return True
    if v in ("off", "0", "no", "false"):
        return False
    raise argparse.ArgumentTypeError("use on or off")


def _printer(board, stop):
    while not stop.is_set():
        try:
            e = board.events.get(timeout=0.2)
        except Exception:
            continue
        if e.kind in ("pulse", "garbled") or (e.kind == "state" and e.text == "status"):
            continue                    # counted in the status line
        mark = "!! " if e.kind in ("reset", "stall", "lost", "restore_failed", "disconnected") else ""
        print("[%8.2fs] %s%s" % (e.t, mark, e.text), flush=True)


def _status_line(board):
    s = board.state
    f = board.measured_hz() if s.get("S") else None
    return ("%s | set %d Hz, brightness %d%% | measured %s | cycles %d | resets %d, stalls %d, "
            "lost %d, garbled %d" % (
                "RUNNING" if s.get("S") else "stopped", s.get("H", 0), P.level_to_percent(s.get("L", 0)),
                "%.3f Hz" % f if f else "-", board.cycles, board.stats["resets"], board.stats["stalls"],
                board.stats["lost"], board.stats["garbled"]))


def _calibrate(board, seconds, assume_yes=False):
    print("measuring for %d s at %d Hz ..." % (seconds, board.state["H"]), flush=True)
    try:
        r = measure(board, seconds)
    except (ValueError, Cancelled) as e:
        print("calibration failed: %s" % e)
        return
    print(describe(r))
    if abs(r["error_ppm"]) < 20:
        print("the stored clock is already within 20 ppm; nothing to change")
        return
    if assume_yes or input("store %.0f Hz on the board? [y/N] " % r["clock"]).strip().lower() == "y":
        board.set_clock(r["clock"])
        print("stored; every frequency now uses the measured clock")


def command(board, text):
    p = text.split()
    if not p:
        return True
    c, args = p[0].lower(), p[1:]
    try:
        if c in ("quit", "exit", "q"):
            return False
        elif c == "status":
            board.query()
            time.sleep(0.2)
            print(_status_line(board))
        elif c == "hz":
            board.set_hz(int(args[0]))
        elif c in ("level", "lumen"):
            board.set_level(int(args[0]))
        elif c in ("centre", "center"):
            board.set_centre(onoff(args[0]))
        elif c == "lock":
            board.set_lock(onoff(args[0]))
        elif c == "start":
            board.start(float(args[0]) * 60 if args else None)
        elif c == "stop":
            board.stop()
        elif c == "mark":
            board.mark(" ".join(args))
        elif c == "calibrate":
            _calibrate(board, int(args[0]) if args else 60)
        else:
            print(__doc__.split("While running, type commands:")[1])
    except (IndexError, ValueError, argparse.ArgumentTypeError) as e:
        print("bad value: %s" % e)
    except LinkError as e:
        print("not sent: %s" % e)
    return True


def main(argv=None):
    ap = argparse.ArgumentParser(prog="redled-cli", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("port", nargs="?", help="serial port (COM3, /dev/ttyUSB0) or SIM")
    ap.add_argument("--list", action="store_true", help="list serial ports and exit")
    ap.add_argument("--baud", default="auto", help="serial speed or 'auto' (default)")
    ap.add_argument("--hz", type=int)
    ap.add_argument("--level", type=int, help="brightness level 1-50 (display shows x2)")
    ap.add_argument("--centre", type=onoff)
    ap.add_argument("--lock", type=onoff, help="lock the front panel")
    ap.add_argument("--start", action="store_true", help="start the stimulus")
    ap.add_argument("--stop", action="store_true", help="stop the stimulus")
    ap.add_argument("--minutes", type=float, help="with --start: stop after this many minutes")
    ap.add_argument("--log", metavar="FOLDER", help="record the session to this folder")
    ap.add_argument("--subject", default="", help="subject / animal ID for the recording")
    ap.add_argument("--note", default="", help="free text stored with the recording")
    ap.add_argument("--calibrate", type=int, metavar="SECONDS", help="measure and store the chip clock")
    ap.add_argument("--yes", action="store_true", help="do not ask before storing the calibration")
    ap.add_argument("--version", action="version", version="redled %s" % __version__)
    a = ap.parse_args(argv)

    if a.list or not a.port:
        ports = list_ports()
        for dev, desc in ports:
            print("%-16s %s" % (dev, desc))
        if not ports:
            print("no serial ports found")
        return 0 if a.list else 2

    try:
        board = connect(a.port, a.baud, report=lambda t: print(t, flush=True))
    except (LinkError, OSError) as e:
        print("error: %s" % e, file=sys.stderr)
        return 1
    print("connected to %s at %d baud, firmware %d" % (board.port, board.baud, board.firmware))
    stop = threading.Event()
    threading.Thread(target=_printer, args=(board, stop), daemon=True).start()
    try:
        if a.log:
            meta = {"subject": a.subject, "note": a.note}
            board.start_recording(os.path.abspath(a.log), meta)
        if a.hz is not None:
            board.set_hz(a.hz)
        if a.level is not None:
            board.set_level(a.level)
        if a.centre is not None:
            board.set_centre(a.centre)
        if a.lock is not None:
            board.set_lock(a.lock)
        if a.stop:
            board.stop()
        if a.start:
            board.start(a.minutes * 60 if a.minutes else None)
        time.sleep(0.3)
        if a.calibrate:
            if not board.state.get("S"):
                board.start()
                time.sleep(0.5)
            _calibrate(board, a.calibrate, a.yes)
            return 0
        print(_status_line(board))
        print("type 'status', 'hz 40', 'level 25', 'start 30', 'stop', 'mark text', 'quit'")
        while board.connected:
            try:
                line = input()
            except EOFError:
                # no console input (run from a script): keep going until the timer ends
                while board.connected and (board.time_left() or 0) > 0:
                    time.sleep(0.5)
                break
            if not command(board, line):
                break
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        print(_status_line(board))
        board.close(unlock=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
