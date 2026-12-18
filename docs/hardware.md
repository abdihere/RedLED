# The board

Two boards mounted back to back on four metal spacers, which also carry the
connections between them (+12 V, LED return, centre LED). The control board:
ATmega8A at 8 MHz on its internal RC oscillator, 3-digit 7-segment display,
rotary encoder, MODE and CENTRE buttons, HERTZ and LUMEN mode LEDs, the LED
array driver (flicker + brightness) and a centre LED. The microcontroller's
serial port goes to a USB-serial chip, so the board appears on the PC as a
serial port (COMx on Windows, `/dev/ttyUSB0` or `/dev/ttyACM0` on Linux).

> The pin map below comes from the manufacturer's firmware. A KiCad
> reconstruction of both boards built around it is in
> [hardware/](../hardware/README.md).

## Pins

| pin | use | notes |
|---|---|---|
| PB0 | HERTZ mode LED | 1 = lit |
| PB1 | display segment e | active low |
| PB2 | **flicker output** (OC1B) | 50 % square wave; low while stopped |
| PB3 | **brightness PWM** (OC2) | inverted PWM, 977 Hz; held high (LEDs off) while stopped |
| PB4 | LUMEN mode LED | 1 = lit |
| PB5 | centre LED | driven through the internal pull-up, as in the original firmware (`CENTRE_PUSH_PULL` in `board.h` makes it a normal output); also ISP SCK |
| PB6, PB7 | digit 1 and 2 select | active low; these are the XTAL pins, so a crystal cannot be fitted without hardware changes |
| PC0-PC5 | segments d, c, g, f, a, b | active low |
| PD0 | RXD | from the USB-serial chip's TX |
| PD1 | TXD | to the USB-serial chip's RX |
| PD2 | encoder A (INT0) | pull-up |
| PD3 | encoder B | pull-up |
| PD4 | unused | |
| PD5 | digit 3 select | active low |
| PD6 | CENTRE button | active low, pull-up |
| PD7 | MODE button | active low, pull-up |

The "LEDs off" levels while the stimulus is stopped (PB2 low, PB3 high) follow
from the original firmware: brightness rises with the PWM compare value in
inverted mode, so the LEDs are on while PB3 is low.

## USB connection

The serial link runs at 38400 baud, 8N1, text lines (see
[protocol.md](protocol.md)). Any common USB-serial chip works: CH340/CH341,
CP2102, FT232. Only RX, TX and GND are used:

| board | USB-serial chip |
|---|---|
| TXD (PD1) | RX |
| RXD (PD0) | TX |
| GND | GND |

The reconstructed board (hardware/) has the USB-serial chip on board and a
3-pin `SERIAL` header (`G RX TX`) for using an Arduino Uno or an external
adapter instead: header RX to the Uno's D1 (TX of its USB chip), header TX to
D0, GND to GND, with an empty sketch on the Uno and its RESET tied to GND.

If the USB-serial circuit connects DTR to the ATmega's RESET (as on Arduino
boards), opening the port would restart the board. The PC software opens the
port with DTR and RTS off to avoid that, but Linux briefly raises DTR when a
port is opened; leave DTR unconnected on the board.

The flicker timing is generated on the board; the USB link only carries
settings and markers. If the PC or the cable fails, the stimulus continues
with its last settings.

## Clock accuracy

There is no crystal. The datasheet specifies the factory-calibrated RC
oscillator to within ±3 % (typical chips are closer), and it drifts with
temperature and supply voltage. The firmware therefore:

1. loads the chip's factory 8 MHz calibration at boot (the flash script copies
   it from the chip's signature row into EEPROM), which brings the serial link
   close to 38400 baud (the PC software adapts to what is left), and
2. computes every flicker period from the real clock frequency measured by the
   PC and stored in EEPROM, which makes the frequencies exact to about 0.01 %.

See [calibration.md](calibration.md).

## Fuses

| fuse | value | meaning |
|---|---|---|
| lfuse | 0x24 | internal RC 8 MHz, slow start-up, brown-out reset enabled at 4.0 V |
| hfuse | 0xD1 | ISP enabled, EEPROM preserved through chip erase |

With brown-out detection a sagging supply causes a clean reset that is
reported as cause B, instead of erratic behaviour. If the 5 V supply is weak
and the board keeps resetting with cause B, use lfuse 0xA4 (brown-out at
2.7 V) and fix the supply.
