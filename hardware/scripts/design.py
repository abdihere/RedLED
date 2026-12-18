"""The redled hardware, described once: parts, footprints, nets and positions.

Both the schematics and the PCBs are generated from this file, so they always
match. Reverse-engineered from photos of the original board (ZECI redled) and
from the firmware's pin map (firmware/src/board.h); see hardware/README.md for
what is known and what is assumed.

Coordinates are millimetres from the board's top-left corner, as seen from the
front (component) side. side "F" = front, "B" = back.
"""

FP = "/usr/share/kicad/footprints"


class Part(object):
    def __init__(self, ref, lib_id, value, footprint, x, y, rot=0, side="F", pins=None,
                 sch=None, fields=None):
        self.ref, self.lib_id, self.value, self.footprint = ref, lib_id, value, footprint
        self.x, self.y, self.rot, self.side = x, y, rot, side
        self.pins = pins or {}        # pin name or number -> net
        self.sch = sch                # (x, y) on the schematic sheet, mm
        self.fields = fields or {}


class Board(object):
    def __init__(self, name, title, width, height):
        self.name, self.title, self.width, self.height = name, title, width, height
        self.parts = []
        self.texts = []               # (text, x, y, size, side, rot)
        self.lines = []               # silkscreen lines (x1, y1, x2, y2, side)
        self.outline = None           # list of segments/arcs, built by the generator
        self.slots = []               # (x, y, w, h) notches cut in from the edge
        self.holes = []               # (x, y) M3 mounting holes
        self.power_nets = {}          # net -> track width mm
        self.zones = ["GND"]
        self.notes = []               # text placed on the schematic

    def add(self, *a, **k):
        p = Part(*a, **k)
        self.parts.append(p)
        return p


# controller size and the spacer pattern, scaled from the photos: the PROG
# header's 2.54 mm pitch gives 7.4 px/mm, and the controller's corner holes
# line up with the four inset screws of the LED panel (about 102 x 63-66 mm)
CTRL_W, CTRL_H = 109.0, 73.0
HOLE_INSET = 3.5
SPACERS = {"TL": (HOLE_INSET, HOLE_INSET), "TR": (CTRL_W - HOLE_INSET, HOLE_INSET),
           "BL": (HOLE_INSET, CTRL_H - HOLE_INSET), "BR": (CTRL_W - HOLE_INSET, CTRL_H - HOLE_INSET)}
SPACER_DX = CTRL_W - 2 * HOLE_INSET          # 102 mm
SPACER_DY = CTRL_H - 2 * HOLE_INSET          # 66 mm: panel spacers sit between LED rows


def scale(b, fx, fy):
    """Stretch a board drawn at the old estimate (100 x 65 mm) to its real size."""
    b.width *= fx
    b.height *= fy
    for p in b.parts:
        p.x, p.y = p.x * fx, p.y * fy
    b.texts = [(t, x * fx, y * fy, size, side, rot) for (t, x, y, size, side, rot) in b.texts]
    b.lines = [(x1 * fx, y1 * fy, x2 * fx, y2 * fy, side) for (x1, y1, x2, y2, side) in b.lines]
    b.slots = [(x * fx, y * fy, w * fx, h) for (x, y, w, h) in b.slots]


R0805 = "Resistor_SMD:R_0805_2012Metric"
C0805 = "Capacitor_SMD:C_0805_2012Metric"
R1206 = "Resistor_SMD:R_1206_3216Metric"
SOT23 = "Package_TO_SOT_SMD:SOT-23"


# --------------------------------------------------------------------------
# controller board: 100 x 65 mm, like the original
# --------------------------------------------------------------------------
def controller():
    b = Board("redled-controller", "Controller", 100.0, 65.0)
    b.slots = [(88.5, 9.0, 11.5, 1.6), (88.5, 54.4, 11.5, 1.6)]       # the two side slots
    b.power_nets = {"+12V": 1.0, "VIN_RAW": 1.0, "VIN_SW": 1.0, "LED_K": 1.2, "GND": 0.6,
                    "+5V": 0.5, "CEN_K": 0.4}
    b.holes = []
    a = b.add

    # ---- power: 12 V jack, switch, reverse-polarity diode, 5 V regulator ----
    a("J1", "Connector:Barrel_Jack", "12V in", "Connector_BarrelJack:BarrelJack_Horizontal",
      8.0, 51.0, 0, "F", {"1": "VIN_RAW", "2": "GND", "3": "GND"}, sch=(30, 40))
    a("SW1", "Switch:SW_SPST", "power", "redled:SW_Rocker_KCD1_2pin",
      15.5, 14.5, 0, "F", {"1": "VIN_RAW", "2": "VIN_SW"}, sch=(50, 40))
    a("D1", "Device:D_Schottky", "SS34", "Diode_SMD:D_SMA",
      24.0, 24.0, 90, "B", {"A": "VIN_SW", "K": "+12V"}, sch=(70, 40))
    a("C1", "Device:C_Polarized", "100u 25V", "Capacitor_THT:CP_Radial_D8.0mm_P3.50mm",
      13.0, 31.0, 0, "F", {"1": "+12V", "2": "GND"}, sch=(85, 50))
    a("C2", "Device:C_Polarized", "100u 25V", "Capacitor_THT:CP_Radial_D8.0mm_P3.50mm",
      13.0, 40.5, 0, "F", {"1": "+12V", "2": "GND"}, sch=(95, 50))
    a("U1", "Regulator_Linear:AMS1117-5.0", "AMS1117-5.0", "Package_TO_SOT_SMD:SOT-223-3_TabPin2",
      44.0, 12.0, 0, "B", {"VI": "+12V", "VO": "+5V", "GND": "GND"}, sch=(115, 40))
    a("C3", "Device:C_Polarized", "470u 16V", "Capacitor_THT:CP_Radial_D10.0mm_P5.00mm",
      37.0, 21.0, 0, "F", {"1": "+5V", "2": "GND"}, sch=(135, 50))
    a("C4", "Device:C", "10u", C0805, 44.0, 18.0, 0, "B", {"1": "+5V", "2": "GND"}, sch=(145, 50))
    a("C5", "Device:C", "100n", C0805, 38.5, 12.0, 90, "B", {"1": "+12V", "2": "GND"}, sch=(100, 50))

    # ---- microcontroller ----
    mcu = {
        "VCC": "+5V", "AVCC": "+5V", "GND": "GND", "AGND": "GND", "AREF": "AREF",
        "PC6/~{RESET}": "RESET",
        "PD0": "RXD", "PD1": "TXD", "PD2": "ENC_A", "PD3": "ENC_B", "PD5": "DIG3",
        "PD6": "BTN_CENTRE", "PD7": "BTN_MODE",
        "PB0": "LED_HZ", "PB1": "SEG_E", "PB2": "FLICKER", "PB3": "PWM", "PB4": "LED_LEVEL",
        "PB5": "CENTRE", "PB6/XTAL1": "DIG1", "PB7/XTAL2": "DIG2",
        "PC0": "SEG_D", "PC1": "SEG_C", "PC2": "SEG_G", "PC3": "SEG_F", "PC4": "SEG_A", "PC5": "SEG_B",
    }
    a("U2", "MCU_Microchip_ATmega:ATmega8-16A", "ATmega8A-AU", "Package_QFP:TQFP-32_7x7mm_P0.8mm",
      55.0, 36.0, 0, "B", mcu, sch=(200, 120))
    a("C6", "Device:C", "100n", C0805, 48.5, 37.0, 90, "B", {"1": "+5V", "2": "GND"}, sch=(160, 70))
    a("C7", "Device:C", "100n", C0805, 61.5, 37.0, 90, "B", {"1": "+5V", "2": "GND"}, sch=(170, 70))
    a("C8", "Device:C", "100n", C0805, 55.0, 43.5, 0, "B", {"1": "AREF", "2": "GND"}, sch=(180, 70))
    a("R1", "Device:R", "10k", R0805, 55.0, 29.0, 0, "B", {"1": "+5V", "2": "RESET"}, sch=(150, 90))

    # ---- USB: USB-C + CH340C, powered from the board's 5 V ----
    a("J4", "Connector:USB_C_Receptacle_USB2.0_16P", "USB-C", "Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12",
      60.0, 3.6, 180, "F",
      {"GND": "GND", "SHIELD": "GND", "VBUS": "VBUS", "CC1": "CC1", "CC2": "CC2",
       "D+": "USB_DP", "D-": "USB_DM"}, sch=(40, 130))
    a("R2", "Device:R", "5.1k", R0805, 52.5, 10.0, 90, "B", {"1": "CC1", "2": "GND"}, sch=(65, 150))
    a("R3", "Device:R", "5.1k", R0805, 67.5, 10.0, 90, "B", {"1": "CC2", "2": "GND"}, sch=(75, 150))
    a("U3", "Interface_USB:CH340C", "CH340C", "Package_SO:SOIC-16_3.9x9.9mm_P1.27mm",
      60.0, 17.0, 90, "B",
      {"VCC": "+5V", "GND": "GND", "V3": "V3", "UD+": "USB_DP", "UD-": "USB_DM",
       "TXD": "CH_TXD", "RXD": "TXD"}, sch=(100, 130))
    # CH340C TX reaches the MCU through 1k, so an adapter on J5 overrides it
    a("R30", "Device:R", "1k", R0805, 52.0, 23.0, 90, "B", {"1": "CH_TXD", "2": "RXD"}, sch=(0, 0))
    # serial header: Arduino Uno (or any 5 V USB-serial adapter) instead of USB-C
    a("J5", "Connector_Generic:Conn_01x03", "SERIAL", "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical",
      33.0, 6.0, 90, "F", {"1": "GND", "2": "RXD", "3": "TXD"}, sch=(0, 0))
    a("C9", "Device:C", "100n", C0805, 52.0, 18.0, 90, "B", {"1": "+5V", "2": "GND"}, sch=(125, 150))
    a("C10", "Device:C", "100n", C0805, 68.0, 18.0, 90, "B", {"1": "V3", "2": "GND"}, sch=(135, 150))

    # ---- programming header (front, like the original "PROG") ----
    a("J3", "Connector_Generic:Conn_01x06", "PROG", "Connector_PinHeader_2.54mm:PinHeader_1x06_P2.54mm_Vertical",
      44.0, 57.5, 90, "F",
      {"1": "+5V", "2": "GND", "3": "RESET", "4": "CENTRE", "5": "LED_LEVEL", "6": "PWM"}, sch=(150, 200))

    # ---- display: 3-digit 0.28" common anode, PNP digit drivers ----
    a("DS1", "Display_Character:CA56-12EWA", "3-digit 0.28in CA", "redled:Display_7Seg_3Digit_0.28in_CA",
      83.0, 22.0, 0, "F",
      {"a": "DSEG_A", "b": "DSEG_B", "c": "DSEG_C", "d": "DSEG_D", "e": "DSEG_E", "f": "DSEG_F",
       "g": "DSEG_G", "CA1": "DCA1", "CA2": "DCA2", "CA3": "DCA3"}, sch=(330, 110))
    for i, s in enumerate("ABCDEFG"):
        a("R%d" % (10 + i), "Device:R", "220", R0805, 69.0, 21.0 + i * 2.6, 0, "B",
          {"1": "SEG_" + s, "2": "DSEG_" + s}, sch=(270, 80 + i * 10))
    for i, (dig, ca, x) in enumerate((("DIG1", "DCA1", 76.0), ("DIG2", "DCA2", 83.0), ("DIG3", "DCA3", 90.0))):
        a("Q%d" % (2 + i), "Transistor_BJT:BC807", "BC807", SOT23, x, 31.0, 180, "B",
          {"B": dig + "_B", "E": "+5V", "C": ca}, sch=(290 + i * 25, 170))
        a("R%d" % (20 + i), "Device:R", "1k", R0805, x, 35.0, 0, "B",
          {"1": dig, "2": dig + "_B"}, sch=(285 + i * 25, 195))

    # ---- LED array driver: logic-level MOSFET, low side ----
    # LEDs on = FLICKER high AND PWM low (brightness PWM is inverted in the firmware)
    a("Q1", "Transistor_FET:IRLZ44N", "IRLZ44N", "Package_TO_SOT_THT:TO-220-3_Horizontal_TabDown",
      77.5, 6.5, 90, "F", {"G": "GATE", "D": "LED_K", "S": "GND"}, sch=(250, 240))
    a("R24", "Device:R", "1k", R0805, 74.0, 14.0, 0, "B", {"1": "FLICKER", "2": "GATE"}, sch=(215, 235))
    a("R25", "Device:R", "100k", R0805, 74.0, 17.0, 0, "B", {"1": "GATE", "2": "GND"}, sch=(235, 255))
    a("Q5", "Transistor_BJT:MMBT3904", "MMBT3904", SOT23, 74.0, 21.0, 0, "B",
      {"B": "PWM_B", "E": "GND", "C": "GATE"}, sch=(225, 270))
    a("R26", "Device:R", "10k", R0805, 74.0, 25.0, 0, "B", {"1": "PWM", "2": "PWM_B"}, sch=(205, 275))

    # ---- centre LED switch: gate driven by the pin's pull-up, as in the original ----
    a("Q6", "Transistor_FET:2N7002", "2N7002", SOT23, 32.0, 31.0, 0, "B",
      {"G": "CENTRE", "S": "GND", "D": "CEN_K"}, sch=(300, 250))
    a("R27", "Device:R", "1M", R0805, 32.0, 35.0, 0, "B", {"1": "CENTRE", "2": "GND"}, sch=(285, 265))

    # ---- front panel ----
    a("ENC1", "Device:RotaryEncoder_Switch", "EC11 (push = MODE)",
      "Rotary_Encoder:RotaryEncoder_Alps_EC11E-Switch_Vertical_H20mm",
      79.0, 43.0, 0, "F", {"A": "ENC_A", "B": "ENC_B", "C": "GND", "S1": "BTN_MODE", "S2": "GND"},
      sch=(330, 170))
    a("SW2", "Switch:SW_Push", "CENTRE", "Button_Switch_THT:SW_PUSH_6mm",
      93.5, 43.0, 90, "F", {"1": "BTN_CENTRE", "2": "GND"}, sch=(360, 170))
    a("D2", "Device:LED", "HERTZ (white)", "LED_THT:LED_D3.0mm", 79.0, 56.0, 0, "F",
      {"A": "LED_HZ_A", "K": "GND"}, sch=(240, 200))
    a("D3", "Device:LED", "LUMEN (red)", "LED_THT:LED_D3.0mm", 85.0, 56.0, 0, "F",
      {"A": "LED_LEVEL_A", "K": "GND"}, sch=(260, 200))
    a("R28", "Device:R", "1k", R0805, 79.0, 51.0, 0, "B", {"1": "LED_HZ", "2": "LED_HZ_A"}, sch=(235, 215))
    a("R29", "Device:R", "1k", R0805, 85.0, 51.0, 0, "B", {"1": "LED_LEVEL", "2": "LED_LEVEL_A"}, sch=(255, 215))

    # ---- silkscreen, as on the original ----
    b.texts = [
        ("INPUT 12V", 13.0, 26.0, 1.2, "F", 0),
        ("PROG", 44.0, 53.5, 1.5, "F", 0),
        ("V G R K I O", 44.0, 61.2, 1.0, "F", 0),
        ("HERTZ", 79.0, 60.5, 1.0, "F", 0),
        ("LUMEN", 85.0, 60.5, 1.0, "F", 0),
        ("center led", 93.5, 50.0, 1.0, "F", 0),
        ("USB", 60.0, 10.0, 1.0, "F", 0),
        ("SERIAL", 33.0, 2.6, 1.0, "F", 0),
        ("G RX TX", 33.0, 9.4, 1.0, "F", 0),
    ]
    b.lines = [(27.0, 2.0, 27.0, 63.0, "F"), (66.0, 2.0, 66.0, 63.0, "F")]
    b.notes = [
        "J4 USB-C with U3 CH340C is the normal PC connection (38400 baud, 8N1).",
        "J5 SERIAL instead: an Arduino Uno as USB-serial adapter (empty sketch, Uno RESET to GND):",
        "  J5 GND to Uno GND,  J5 RX to Uno D1,  J5 TX to Uno D0.  Or any 5 V USB-serial adapter: RX to its TX, TX to its RX.",
        "  R30 lets the adapter override U3, but leave the USB-C cable unplugged while J5 is used.",
        "J3 PROG: ISP programming (USBasp, or an Arduino Uno running ArduinoISP): V=+5V G=GND R=RESET K=SCK I=MISO O=MOSI.",
    ]
    scale(b, CTRL_W / 100.0, CTRL_H / 65.0)

    # The LED panel sits back to back on four metal spacers, which carry its
    # connections. Seen from the controller's front the panel is mirrored, so
    # the panel's top-right spacer lands on the controller's top-left hole.
    for ref, (x, y), net in (("H1", SPACERS["TL"], "+12V"), ("H2", SPACERS["TR"], "CEN_K"),
                             ("H3", SPACERS["BL"], "LED_K"), ("H4", SPACERS["BR"], "GND")):
        a(ref, "Mechanical:MountingHole_Pad", "spacer M3", "redled:Spacer_M3_Pad5.6",
          x, y, 0, "F", {"1": net}, sch=(0, 0))
        b.texts.append((net.replace("_K", "-"),
                        x + (6.5 if x < CTRL_W / 2 else -6.5), y, 1.0, "B", 0))
    return b


# --------------------------------------------------------------------------
# LED panel: 10 x 10 white 5 mm LEDs + centre LED, 120 x 120 mm
# --------------------------------------------------------------------------
PITCH = 11.0


def panel():
    b = Board("redled-panel", "LED panel", 120.0, 120.0)
    b.holes = [(4.5, 4.5), (115.5, 4.5), (4.5, 115.5), (115.5, 115.5)]
    b.power_nets = {"+12V": 1.0, "LED_K": 1.0, "CEN_K": 0.4, "GND": 0.6}
    b.zones = []
    a = b.add
    off = 60.0 - 4.5 * PITCH
    n = 0
    for col in range(10):
        x = off + col * PITCH
        # columns left of the centre are mirrored (anode and resistor on the left),
        # which keeps the middle gap free for the centre LED and its wiring
        rot = 180 if col <= 4 else 0
        side_x = -1 if col <= 4 else 1
        for pair in range(5):
            n += 1
            r1, r2 = 2 * pair, 2 * pair + 1
            y1, y2 = off + r1 * PITCH, off + r2 * PITCH
            top = "S%d_A" % n
            mid = "S%d_M" % n
            ra = 10 * r1 + col + 1
            rb = 10 * r2 + col + 1
            sx, sy = 25 + col * 28, 30 + pair * 36
            a("D%d" % ra, "Device:LED", "white 5mm", "LED_THT:LED_D5.0mm", x, y1, rot, "F",
              {"A": top, "K": mid}, sch=(sx, sy))
            a("D%d" % rb, "Device:LED", "white 5mm", "LED_THT:LED_D5.0mm", x, y2, rot, "F",
              {"A": mid, "K": "LED_K"}, sch=(sx, sy + 13))
            a("R%d" % n, "Device:R", "330", R1206, x + side_x * PITCH / 2, (y1 + y2) / 2, 90, "B",
              {"1": top, "2": "+12V"}, sch=(sx + 12, sy + 6))
    a("D101", "Device:LED", "centre LED 3mm", "LED_THT:LED_D3.0mm", 60.0, 60.0, 0, "F",
      {"A": "CEN_A", "K": "CEN_K"}, sch=(310, 50))
    a("R51", "Device:R", "510", R1206, 60.0, 66.0, 90, "B", {"1": "CEN_A", "2": "+12V"}, sch=(310, 35))
    # spacer contacts, mirrored relative to the controller (back to back)
    cx, cy = 60.0, 60.0
    for ref, (sx, sy), net in (("H5", (-1, -1), "CEN_K"), ("H6", (1, -1), "+12V"),
                               ("H7", (1, 1), "LED_K")):
        a(ref, "Mechanical:MountingHole_Pad", "spacer M3", "redled:Spacer_M3_Pad5.6",
          cx + sx * SPACER_DX / 2, cy + sy * SPACER_DY / 2, 0, "F", {"1": net}, sch=(0, 0))
    a("H8", "Mechanical:MountingHole_Pad", "spacer M3 (mechanical)", "redled:Spacer_M3_Pad5.6",
      cx - SPACER_DX / 2, cy + SPACER_DY / 2, 0, "F", {}, sch=(0, 0))
    b.texts = [("CEN-", cx - SPACER_DX / 2, cy - SPACER_DY / 2 + 4.5, 1.0, "B", 0),
               ("+12V", cx + SPACER_DX / 2, cy - SPACER_DY / 2 + 4.5, 1.0, "B", 0),
               ("LED-", cx + SPACER_DX / 2, cy + SPACER_DY / 2 - 4.5, 1.0, "B", 0)]
    return b


BOARDS = {"controller": controller, "panel": panel}
