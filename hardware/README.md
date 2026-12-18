# Hardware (KiCad 7)

A reconstruction of the redled stimulator in KiCad, from photos of the original
(ZECI) boards and the firmware's pin map. It is laid out like the original and
runs firmware 6 unchanged, with a USB-C port on the board instead of an external
USB-serial adapter.

| | |
|---|---|
| `controller/` | control board, 100 x 65 mm, 2 layers |
| `panel/` | LED panel, 120 x 120 mm, 2 layers: 10 x 10 white 5 mm LEDs + a 3 mm centre LED |
| `lib/redled.pretty` | footprints not in the KiCad library (rocker switch, 0.28" 3-digit display) |
| `scripts/` | the generator: `design.py` describes both boards; schematics and PCBs are built from it |
| `*/output/` | schematic PDF, parts list (CSV), DRC report, gerbers + drill (zip), front/back views |

| board | status |
|---|---|
| LED panel | complete: routed, DRC clean, gerbers ready to order |
| controller | placed, every pad on its net, ground pours; **traces not routed yet** (see below) |

## How it maps to the original

From the photos: 12 V barrel jack, rocker switch and two 100 µF capacitors on the
left; a 470 µF capacitor, the PROG header and the logo in the middle; a TO-220
MOSFET ("IOR" = International Rectifier), the 0.28" 3-digit display, the rotary
knob, the "center led" button and the HERTZ / LUMEN LEDs on the right; the
ATmega8A (TQFP-32), regulator and small parts on the back. Only one push button
is fitted, so **MODE is the encoder's push switch**.

From the firmware (pin functions are unchanged, see `docs/hardware.md`):

| function | circuit in this design |
|---|---|
| segments PC0-PC5, PB1 | 220 Ω to the display segments (active low) |
| digits PB6, PB7, PD5 | BC807 PNP high-side switches (active low) |
| flicker PB2, brightness PB3 | IRLZ44N low-side switch for the whole array. Gate fed from PB2 through 1 kΩ; an MMBT3904 pulls the gate low while PB3 is high. LEDs light when PB2 is high and PB3 is low, which matches the firmware's inverted PWM |
| centre LED PB5 | 2N7002; its gate is driven by the pin's internal pull-up, which is how the original firmware drives PB5 |
| HERTZ PB0, LUMEN PB4 | LEDs with 1 kΩ |
| encoder PD2/PD3, MODE PD7, CENTRE PD6 | to GND, internal pull-ups |
| serial PD0/PD1 | CH340C USB-serial, USB-C, powered from the board's 5 V (the port appears when the board is switched on) |

Added: SS34 reverse-polarity diode, AMS1117-5.0 regulator, decoupling, 5.1 kΩ
USB-C CC resistors.

LED panel: 50 strings of 2 white LEDs with 330 Ω (about 17 mA each, about 0.9 A
at 12 V for the full panel, so use a 12 V supply of at least 1.5 A). +12 V
reaches the resistors through the back copper pour and the LED return the
cathodes through the front pour. Three wires to the controller: +12 V, LED−
(MOSFET drain), centre LED cathode.

### Not known from the photos

- The original's exact parts and values (MOSFET type, resistor values, how the
  LED strings are wired on the original panel). The values here are chosen to
  work; measure the original if you need to match its brightness.
- The display pinout: the footprint uses the common CA56-12 pinout (12 pins,
  pin 6 unused). Check it against the display you buy.
- Board outline and hole positions are scaled from the photos (about ±2 mm).

## Routing the controller

The traces still have to be added. Either route it by hand in KiCad, or use the
Freerouting autorouter:

1. open `controller/redled-controller.kicad_pcb` in KiCad,
2. *File > Export > Specctra DSN*,
3. open the `.dsn` in Freerouting (freerouting.app), run it, save the `.ses`,
4. *File > Import > Specctra Session*, then *Edit > Fill All Zones* and run DRC.

Power nets have wider tracks set in the net classes (1.0-1.2 mm for 12 V and
the LED return).

`scripts/pcbgen.py` can do this automatically when a Freerouting `.jar` is
given: `FREEROUTING=/path/freerouting.jar python3 pcbgen.py controller`.

## Regenerating

Needs KiCad 7 with its Python module and libraries (`apt install kicad
kicad-footprints kicad-symbols`, or `nix develop .#hardware`) and `rsvg-convert`.

```
cd hardware/scripts
python3 pcbgen.py all     # PCBs, DRC, gerbers, views
python3 schgen.py all     # schematics, netlist check against design.py, PDFs, BOM
```

`schgen.py` exports each schematic's netlist with KiCad and compares it with
`design.py` net by net. Change the design in `design.py`, not in the generated
files, or the next run overwrites your edits. To take the design over in
KiCad by hand, stop using the scripts: the schematic and PCB are linked, so
*Update PCB from Schematic* works.

## Ordering

Upload `*/output/*-gerbers.zip` to any PCB maker (2 layers, 1.6 mm, 1 oz,
HASL). The smallest feature is the 0.5 mm pitch of the USB-C connector, which
standard processes handle.
