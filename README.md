![redled](docs/img/header.png)

# redled

[![build and test](https://github.com/abdihere/RedLED/actions/workflows/ci.yml/badge.svg)](https://github.com/abdihere/RedLED/actions/workflows/ci.yml)

An open flicker LED stimulator: hardware, firmware and PC software. A 10 x 10
LED panel flickers as a square wave at 1-100 Hz and a set brightness, with a
centre LED that flashes at random intervals. A 3-digit display, a knob and two
buttons run it stand-alone; over USB, RedLED Control sets it up, records every
flicker edge with a timestamp, and watches for faults.

![RedLED Control](docs/img/gui.png)

## What is in here

**Firmware 6** (`firmware/`)

- Exact flicker frequency: the chip's RC oscillator is calibrated (factory
  calibration loaded at boot, plus a measured clock value stored on the chip),
  so 40 Hz is 40.00 Hz, not 38-41 Hz.
- Frequency changes without a short or long half-cycle; start/stop from the PC
  or the panel; "OFF" on the display when stopped.
- Every flicker edge is reported to the PC with a cycle number, so lost
  markers are detected and cycles can be counted exactly.
- Settings, panel lock and run state survive power cuts and resets; every
  restart is reported with its cause (power, brown-out, reset pin, watchdog).
- Watchdog, brown-out reset, debounced buttons, flicker-free 333 Hz display.
- Tested in an AVR simulator against the compiled firmware (42 checks).

**Hardware** (`hardware/`)

- KiCad schematics and PCBs of the controller (ATmega8A, USB-C, display,
  knob, MOSFET LED driver) and the 10 x 10 LED panel; gerbers ready to order.
- The boards mount back to back on four metal spacers that also carry 12 V,
  the LED return and the centre LED: no cables between them.
- Generated from one description (`design.py`): the schematics' netlists are
  checked against it, the controller is routed by the project's own two-layer
  autorouter, and both boards pass KiCad's DRC with no errors.

**RedLED Control** (`host/`) for Windows 7-11 and Linux (NixOS: flake)

- Finds the board, connects, and detects the serial speed automatically.
- Frequency, brightness, centre-LED sequence, panel lock, start/stop, timed runs.
- Live measured frequency and a 5-minute chart, cycle count.
- Alarms for board resets, stalled flicker and lost markers; after a reset the
  settings are restored and confirmed automatically.
- Recording to CSV (every flicker edge, setting change, alarm and marker) with
  a JSON file of session details; markers with F2.
- One-click clock calibration.
- `redled-cli` for scripted sessions, and a simulated board (`SIM`) to try
  everything without hardware.

## Quick start

0. **Build the boards**: order `hardware/*/output/*-gerbers.zip` and the parts
   in `*-bom.csv`; see [hardware/README.md](hardware/README.md).
1. **Flash the firmware once** with an ISP programmer (USBasp or similar):
   `firmware/scripts/flash.bat usbasp` on Windows or
   `sh firmware/scripts/flash.sh -c usbasp` on Linux. Details:
   [docs/flashing.md](docs/flashing.md).
2. **Install the PC software**: `RedLED.exe` from the
   [releases](https://github.com/abdihere/RedLED/releases) (Windows, no Python needed), the Linux binary, or
   `pip install ./host`. See [docs/install.md](docs/install.md).
3. **Connect the board's USB cable**, start RedLED Control, pick the port and
   press *Connect*.
4. **Calibrate the clock once** (*Board > Calibrate clock*, 60 s, after a
   10-minute warm-up). See [docs/calibration.md](docs/calibration.md).
5. Set the frequency and brightness, start *Recording*, press *Start*.

No board at hand? Pick *SIM* in the port list, or run `redled-cli SIM --start`.

## Documentation

| | |
|---|---|
| [docs/install.md](docs/install.md) | installing on Windows 7+ and Linux, USB drivers |
| [docs/usage.md](docs/usage.md) | the GUI, the command line, the front panel |
| [docs/hardware.md](docs/hardware.md) | the board, pins, USB connection |
| [hardware/README.md](hardware/README.md) | the circuit, schematics, PCBs, routing, ordering |
| [docs/flashing.md](docs/flashing.md) | programmer, fuses, flashing |
| [docs/calibration.md](docs/calibration.md) | why and how the clock is calibrated |
| [docs/data-format.md](docs/data-format.md) | the CSV and JSON files, analysis example |
| [docs/protocol.md](docs/protocol.md) | the serial protocol |
| [docs/development.md](docs/development.md) | building, tests, simulator, releases |

## Repository layout

```
firmware/
  src/            firmware 6 (C, avr-gcc)
  test/           simulator test harness (simavr)
  scripts/        flash and fuse scripts for Windows and Linux
  prebuilt/       redled.hex, ready to flash
host/
  redled/         Python package: protocol, board link, GUI, CLI, simulated board
  tests/          pytest suite (runs against the simulated board)
  packaging/      PyInstaller builds for Windows and Linux
docs/
hardware/
  controller/     KiCad project of the control board
  panel/          KiCad project of the LED panel
  scripts/        generator (design.py describes both boards) and autorouter
.github/workflows/ci.yml   builds and tests everything; releases on version tags
flake.nix                  Nix / NixOS: package, app, dev shell, NixOS module
```

## Tested

Every push runs the whole chain on GitHub Actions: the firmware is compiled
and run in the simavr AVR simulator (42 checks: timing, EEPROM, panel, serial
protocol, resets); the PC software's tests run on Python 3.8 and 3.12, five of
them against the compiled firmware in the simulator; the Windows `.exe` and
the Linux binary are built; version tags publish them as a release.

## Licence

Firmware, PC software, scripts and documentation: [MIT](LICENSE).
Hardware (`hardware/`: schematics, PCB layouts, footprints, gerbers):
[CERN-OHL-P v2](hardware/LICENSE).
