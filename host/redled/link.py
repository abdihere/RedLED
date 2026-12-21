"""Finding and opening the board's serial port, and finding its real speed.

The board runs on its internal RC oscillator. Once flashed with the factory
oscillator calibration it is within about 1 % of 38400 baud, but an
uncalibrated or warm chip can be a few percent off, and at more than about
2.5 % the long status line arrives garbled. auto_baud() tries the speeds a
USB-serial chip can produce around 38400 and picks the middle of the range
where the board's replies come through clean.
"""
import re
import time

from . import protocol as P

_OLD_STATUS = re.compile(r"Q,H\d+,L\d+,M[01],S[01],K[01]")     # older firmware
# Rates near 38400 that USB-serial chips produce exactly or nearly
# (2 MHz / n for 16 MHz AVR-based bridges; CH340, CP210x and FTDI get close).
AUTO_BAUDS = [37037, 37736, 38400, 39216, 40000, 40816, 41667, 42553]


def list_ports():
    """[(device, description)] for the serial ports on this computer."""
    try:
        from serial.tools import list_ports as lp
    except ImportError:
        return []
    ports = []
    for p in sorted(lp.comports(), key=lambda p: p.device):
        desc = p.description or ""
        if p.device in desc:
            desc = desc.replace("(%s)" % p.device, "").strip()
        ports.append((p.device, desc))
    return ports


def likely_board(description):
    """True for descriptions of common USB-serial bridges."""
    d = description.lower()
    return any(k in d for k in ("ch340", "ch341", "cp210", "ft232", "ftdi", "usb-serial",
                                "usb serial", "uart", "pl2303", "arduino"))


def open_port(port, baud=P.BAUD, timeout=0.05):
    """Open a serial port without pulsing DTR/RTS where the OS allows it, so a
    board whose USB bridge wires DTR to RESET is not restarted by connecting."""
    from .sim import SIM_PORT, SimulatedSerial
    if port.upper().startswith(SIM_PORT):
        err = 1.0
        if ":" in port:                       # "SIM:1.03" = clock 3 % fast
            err = float(port.split(":", 1)[1])
        return SimulatedSerial(clock_error=err)
    import serial
    ser = serial.Serial()
    ser.port = port
    ser.baudrate = baud
    ser.timeout = timeout
    ser.write_timeout = 1.0
    ser.dtr = False
    ser.rts = False
    ser.open()
    return ser


def _read_for(ser, seconds):
    buf = b""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        buf += ser.read(ser.in_waiting or 1)
    return buf


def probe(ser, baud, tries=3, wait=0.25):
    """Ask for the status `tries` times at one speed and grade the replies."""
    ser.baudrate = baud
    time.sleep(0.03)
    ser.reset_input_buffer()
    r = {"baud": baud, "status": 0, "clean": 0, "garbled": 0, "rejects": 0, "bytes": 0,
         "old_firmware": 0, "info": None}
    pending = b""
    first = True                 # the first piece may be the tail of a line already under way
    for _ in range(tries):
        # the leading newline ends any half line of garbage the board may hold
        ser.write(b"\n?\n")
        buf = _read_for(ser, wait)
        r["bytes"] += len(buf)
        pending += buf
        got_status = False
        while b"\n" in pending:
            raw, pending = pending.split(b"\n", 1)
            line = raw.decode("ascii", "replace").strip()
            if not line:
                continue
            m = P.parse(line)
            if first:
                first = False
                if m.kind == "garbled":
                    continue
            if m.kind == "garbled":
                if _OLD_STATUS.fullmatch(line):
                    r["old_firmware"] += 1
                r["garbled"] += 1
                continue
            r["clean"] += 1
            if m.kind == "reject":
                r["rejects"] += 1
            if m.kind == "status":
                got_status = True
                r["info"] = m.value
        r["status"] += got_status
    return r


class LinkError(Exception):
    pass


def auto_baud(ser, report=None):
    """Find the speed the board really uses; returns (baud, status dict).

    report(text) is called with progress lines. Raises LinkError with an
    explanation when the board cannot be read at any speed."""
    say = report or (lambda text: None)
    tries = 3

    def ok(r):
        return r["status"] == tries and r["garbled"] == 0

    # fast path: a calibrated board reads cleanly at 38400 and both neighbours
    results = {}
    for b in (38400, 37736, 39216):
        results[b] = probe(ser, b, tries)
        if not ok(results[b]):
            break
    if all(b in results and ok(results[b]) for b in (38400, 37736, 39216)):
        ser.baudrate = 38400
        say("board answers cleanly at 38400 baud")
        return 38400, results[38400]["info"]

    say("searching for the board's serial speed ...")
    for b in AUTO_BAUDS:
        if b not in results:
            results[b] = probe(ser, b, tries)
        r = results[b]
        say("  %6d baud: %d/%d status replies, %d good lines, %d garbled"
            % (b, r["status"], tries, r["clean"], r["garbled"]))
    clean = [b for b in AUTO_BAUDS if ok(results[b])]
    if clean:
        best = clean[len(clean) // 2]
        ser.baudrate = best
        ser.write(b"\n")              # end any garbage the slow/fast probes left in the board
        say("using %d baud (clean from %d to %d)" % (best, clean[0], clean[-1]))
        return best, results[best]["info"]

    best = max(AUTO_BAUDS, key=lambda b: (results[b]["status"], -results[b]["garbled"]))
    if results[best]["status"]:
        ser.baudrate = best
        ser.write(b"\n")
        say("no fully clean speed; using %d baud (expect some garbled lines)" % best)
        return best, results[best]["info"]

    if any(r["old_firmware"] for r in results.values()):
        raise LinkError("This board runs an older firmware. Flash firmware 6 "
                        "(see docs/flashing.md).")
    total = sum(r["bytes"] for r in results.values())
    clean_lines = sum(r["clean"] for r in results.values())
    rejects = sum(r["rejects"] for r in results.values())
    if total == 0:
        raise LinkError(
            "Nothing received from the board on %s. Check that the board is powered, "
            "the USB cable is plugged in, and this is the board's port." % ser.port)
    if clean_lines and not rejects:
        raise LinkError(
            "The board's markers arrive but it never answers commands: the PC -> board "
            "direction is broken (RX line of the USB-serial interface).")
    raise LinkError(
        "The board is sending (%d bytes) but its replies are unreadable at every speed. "
        "Is the firmware version 6 flashed?" % total)
