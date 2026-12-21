# Hardware (KiCad 7)

Two boards, mounted back to back on four metal spacers that also carry the
connections between them. Both are routed, pass KiCad's design rule check with
no errors, and come with gerbers ready to order.

| | |
|---|---|
| `controller/` | control board, 109 x 73 mm, 2 layers: ATmega8A, USB-C, display, knob, LED driver |
| `panel/` | LED panel, 120 x 120 mm, 2 layers: 10 x 10 white 5 mm LEDs + a 3 mm centre LED |
| `lib/redled.pretty` | footprints not in the KiCad library (rocker switch, 0.28" 3-digit display, spacer contact) |
| `scripts/` | the generator: `design.py` describes both boards; schematics, PCBs and routing are built from it |
| `*/output/` | schematic PDF, parts list (CSV), DRC report, gerbers + drill (zip), front/back views |

![controller, front and back](controller/output/redled-controller-front.png)

## Circuit

**Power.** 12 V barrel jack, rocker switch, SS34 reverse-polarity diode,
AMS1117-5.0 regulator for the logic. The LED panel runs from the 12 V rail.

**Controller.** ATmega8A (TQFP-32) on its internal 8 MHz oscillator. Pin
functions are those in [`firmware/src/board.h`](../firmware/src/board.h):

| function | circuit |
|---|---|
| segments PC0-PC5, PB1 | 220 Ω to the display segments (active low) |
| digits PB6, PB7, PD5 | BC807 PNP high-side switches (active low) |
| flicker PB2, brightness PB3 | IRLZ44N low-side switch for the whole array. Gate fed from PB2 through 1 kΩ, 100 kΩ pull-down; an MMBT3904 pulls the gate low while PB3 is high. The LEDs light while PB2 is high and PB3 is low, matching the firmware's inverted PWM |
| centre LED PB5 | 2N7002, gate driven by the pin's internal pull-up, 1 MΩ to GND |
| HERTZ PB0, LUMEN PB4 | front LEDs with 1 kΩ |
| encoder PD2/PD3, MODE PD7, CENTRE PD6 | switches to GND, internal pull-ups; MODE is the encoder's push switch |
| serial PD0/PD1 | CH340C USB-serial and a USB-C port (5.1 kΩ CC resistors), powered from the board's 5 V |
| serial header J5 | `G RX TX`, for an Arduino Uno used as a USB-serial adapter (empty sketch, RESET to GND; RX to D1, TX to D0) or any 5 V adapter. The CH340C feeds RX through 1 kΩ, so an adapter on J5 overrides it |
| PROG header J3 | ISP (`V G R K I O` = 5 V, GND, RESET, SCK, MISO, MOSI): USBasp, or an Arduino Uno running ArduinoISP |

**LED panel.** 50 strings of two white LEDs with 330 Ω each (about 17 mA per
string, 0.9 A for the full panel; use a 12 V supply of 1.5 A or more). +12 V
reaches the resistors through the back copper pour, and the LED return the
cathodes through the front pour. The centre LED has its own 510 Ω resistor and
switch.

### Spacers: how the boards connect

There are no wires between the boards. The panel sits back to back on the
controller on four M3 metal spacers, and each spacer joins a plated 5.6 mm pad
on one board to a pad on the other:

| controller hole (seen from its front) | panel hole (seen from the LED side) | net |
|---|---|---|
| top left | top right | +12 V |
| top right | top left | centre LED cathode (CEN−) |
| bottom left | bottom right | LED return (LED−, MOSFET drain) |
| bottom right | bottom left | GND on the controller, mechanical on the panel |

Left and right swap because the boards face away from each other. The pattern
is 102 x 66 mm; on the panel the spacers sit between LED rows 2-3 and 8-9. Use
metal spacers and bare-metal screws and washers: the LED return carries up to
0.9 A.

## Routing

The panel is regular, so it is routed by rule (`route_panel` in `pcbgen.py`).

The controller is routed by `scripts/gridroute`, a two-layer maze router
written for this project (A* search in C, board rasterised with OpenCV):

- every net is routed on a 0.1 mm grid with its net class width (1.0-1.2 mm
  for 12 V and the LED return, 0.5 mm for 5 V, 0.2 mm for signals) and
  clearance, narrowing only where a pin pitch requires it;
- a net that does not fit is routed through the existing tracks at a cost per
  crossing; the nets it crosses are taken up and routed again (rip-up and
  reroute, with crossings of often-moved nets getting dearer each time);
- GND is a copper pour on both layers; pieces of the pour that end up
  separated are joined with short tracks and vias until all GND copper is one
  piece.

KiCad's DRC then checks the result (`*/output/drc.txt`): no errors and no
unconnected items on either board. The only warnings are library footprint
outlines on the silkscreen that cross the board edge (the USB-C receptacle
overhangs it by design) or a spacer pad; the gerber export clips silkscreen at
the board edge and at every solder mask opening.

## Regenerating

Needs KiCad 7 with its Python module and libraries (`apt install kicad
kicad-footprints kicad-symbols`), a C compiler, NumPy and OpenCV for the same
Python (`pip install numpy opencv-python-headless`) and `rsvg-convert`. The
files in the repository were made this way on Ubuntu 24.04 with KiCad 7.0.

```
cd hardware/scripts
python3 pcbgen.py all     # PCBs, routing, DRC, gerbers, views (about 20 min)
python3 schgen.py all     # schematics, netlist check against design.py, PDFs, BOM
```

`schgen.py` exports each schematic's netlist with KiCad and compares it with
`design.py` net by net. Change the design in `design.py`, not in the generated
files, or the next run overwrites your edits. The schematic and PCB are
linked, so after taking a board over in KiCad by hand, *Update PCB from
Schematic* works as usual.

## Ordering

Upload `*/output/*-gerbers.zip` to any PCB maker: 2 layers, 1.6 mm, 1 oz,
HASL. The finest features are 0.15 mm clearance and the 0.5 mm pitch of the
USB-C connector, within every standard process. Parts: `*/output/*-bom.csv`.

## Licence

The hardware design files are released under the
[CERN Open Hardware Licence v2 - Permissive](LICENSE) (CERN-OHL-P-2.0).
