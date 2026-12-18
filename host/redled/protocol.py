"""The redled serial protocol (firmware 6): text lines, 38400 baud 8N1.

PC -> board                         board -> PC
  ?          status                   R,<c>    boot; c = P power-on, B brown-out,
  H<1-100>   frequency, Hz                     E reset pin, W watchdog, ? unknown
  L<1-50>    brightness level         V6       firmware version
  C0 / C1    centre-LED sequence      Q,...    status (see STATUS_RE)
  K0 / K1    lock the front panel     H L M C K S T <n>   a setting changed
  M0 / M1    display: level / Hz      P1 / P0  centre LED pulse on / off
  S0 / S1    stimulus stop / start    U<n>     flicker rising edge, cycle n (1, 2, ...)
  T<n>       measured CPU clock, Hz   D        flicker falling edge
  Z          factory defaults         X,<c>    command <c> rejected

See docs/protocol.md for the details.
"""
import re

BAUD = 38400
HZ_MIN, HZ_MAX = 1, 100
LEVEL_MIN, LEVEL_MAX = 1, 50
CLOCK_MIN, CLOCK_MAX = 7000000, 9000000
NOMINAL_CLOCK = 8000000

STATUS_RE = re.compile(
    r"Q,V(?P<V>\d+),H(?P<H>\d+),L(?P<L>\d+),M(?P<M>[01]),C(?P<C>[01]),K(?P<K>[01]),"
    r"S(?P<S>[01]),N(?P<N>\d+),T(?P<T>\d+),O(?P<O>\d+)")
_SETTING_RE = re.compile(r"([HLT])(\d{1,7})|([MCKS])([01])")
_RISE_RE = re.compile(r"U(\d{1,5})")

# names used in logs and in the GUI
SETTING_NAMES = {"H": "hz", "L": "level", "M": "hz_display", "C": "centre",
                 "K": "lock", "S": "running", "T": "clock"}


class Msg(object):
    """One parsed line from the board."""
    __slots__ = ("kind", "value", "raw")

    def __init__(self, kind, value, raw):
        self.kind = kind      # rise fall boot version status set pulse reject garbled
        self.value = value
        self.raw = raw

    def __repr__(self):
        return "Msg(%r, %r)" % (self.kind, self.value)


def parse(line):
    """Parse one line (without the newline). Unknown or damaged lines give
    kind 'garbled' so they are never mistaken for markers."""
    if line == "D":
        return Msg("fall", None, line)
    m = _RISE_RE.fullmatch(line)
    if m:
        return Msg("rise", int(m.group(1)), line)
    if len(line) == 3 and line.startswith("R,") and line[2] in "PBEW?":
        return Msg("boot", line[2], line)
    if line.startswith("Q,"):
        m = STATUS_RE.fullmatch(line)
        if m:
            return Msg("status", {k: int(v) for k, v in m.groupdict().items()}, line)
        return Msg("garbled", line, line)
    if line.startswith("V") and line[1:].isdigit() and len(line) < 6:
        return Msg("version", int(line[1:]), line)
    if line in ("P0", "P1"):
        return Msg("pulse", int(line[1]), line)
    if len(line) == 3 and line.startswith("X,"):
        return Msg("reject", line[2], line)
    m = _SETTING_RE.fullmatch(line)
    if m:
        key = m.group(1) or m.group(3)
        val = int(m.group(2) or m.group(4))
        if _valid_setting(key, val):
            return Msg("set", (key, val), line)
    return Msg("garbled", line, line)


def _valid_setting(key, val):
    if key == "H":
        return HZ_MIN <= val <= HZ_MAX
    if key == "L":
        return LEVEL_MIN <= val <= LEVEL_MAX
    if key == "T":
        return CLOCK_MIN <= val <= CLOCK_MAX
    return val in (0, 1)


def is_clean(line):
    return parse(line).kind != "garbled"


# ---- commands --------------------------------------------------------------
def _check(name, value, lo, hi):
    value = int(value)
    if not lo <= value <= hi:
        raise ValueError("%s must be %d-%d (got %d)" % (name, lo, hi, value))
    return value


def cmd_hz(hz):
    return "H%d" % _check("frequency", hz, HZ_MIN, HZ_MAX)


def cmd_level(level):
    return "L%d" % _check("brightness level", level, LEVEL_MIN, LEVEL_MAX)


def cmd_clock(hz):
    return "T%d" % _check("clock", hz, CLOCK_MIN, CLOCK_MAX)


def cmd_flag(key, on):
    if key not in "CKMS" or len(key) != 1:
        raise ValueError("unknown flag %r" % key)
    return "%s%d" % (key, 1 if on else 0)


def level_to_percent(level):
    """The board's display shows the brightness level times two."""
    return level * 2


# ---- timing model of the firmware -----------------------------------------
def timer_divider(hz):
    return 8 if hz >= 8 else 64


def half_period_ticks(clock, hz):
    """Timer ticks per half cycle, as the firmware computes them."""
    den = 2 * timer_divider(hz) * hz
    n = (clock + den // 2) // den
    return max(2, min(65536, n))


def output_frequency(true_clock, assumed_clock, hz):
    """Flicker frequency the board really produces when the firmware believes
    its clock is assumed_clock and the chip actually runs at true_clock."""
    n = half_period_ticks(assumed_clock, hz)
    return true_clock / (2.0 * timer_divider(hz) * n)


def clock_from_measurement(assumed_clock, hz, measured_hz):
    """The chip's real clock, from a measured flicker frequency."""
    n = half_period_ticks(assumed_clock, hz)
    return measured_hz * 2.0 * timer_divider(hz) * n
