# Development

## Tools

- Firmware: avr-gcc, avr-libc, avrdude, and for the tests simavr + libelf.
  Debian/Ubuntu: `sudo apt install gcc-avr avr-libc avrdude simavr libsimavr-dev libelf-dev`
- PC software: Python 3.8 or newer with tkinter (Debian/Ubuntu:
  `sudo apt install python3-venv python3-tk`), in a virtual environment:

  ```
  cd host
  python3 -m venv .venv
  . .venv/bin/activate              # Windows: .venv\Scripts\activate
  pip install -e .[test]            # pyserial + pytest; -e: edits take effect at once
  ```

On NixOS / with Nix: `nix develop` gives all of the above (Python with
tkinter, pyserial and pytest, avr-gcc, avrdude, simavr). `nix build .#firmware`
builds the hex, `nix build` the PC software.

## Firmware

```
cd firmware
make            # build/redled.hex
make size
make test       # simavr: runs the compiled firmware and checks it
make prebuilt   # copy the build to prebuilt/redled.hex (commit it with a release)
```

Source layout (`firmware/src`):

| file | |
|---|---|
| `config.h` | version, baud rate, ranges, defaults, timings |
| `board.h` | pin map and small pin helpers |
| `main.c` | start-up, 1 ms tick, encoder, buttons, commands, centre LED, saving |
| `stim.c` | flicker (Timer1 / OC1B) and brightness (Timer2 / OC2) |
| `uart.c` | serial port: whole-line transmit queue, command receive |
| `display.c` | 7-segment multiplexing |
| `settings.c` | EEPROM layout and load/save |

`test/simbridge.c` runs the firmware in the simulator in real time and makes
its serial port a pseudo-terminal, so the PC software can be used with the
real firmware and no hardware:

```
make -C firmware && make -C firmware/test
./firmware/test/build/simbridge firmware/build/redled.elf     # prints /dev/pts/N
redled-cli /dev/pts/N                                          # or the GUI
kill -USR1 <pid of simbridge>                                  # reset the chip
```

`host/tests/test_firmware_sim.py` uses it (see below).

`test/simtest.c` loads the ELF into simavr's ATmega8 model and checks the
boot messages, the flicker half-periods to the CPU cycle, glitch-free
frequency changes, the clock trim, stop/start, command validation, the
knob and buttons, the panel lock and unlock combination, the centre-LED
timing, EEPROM persistence across a reset, the OSCCAL check byte, and that
no serial lines are dropped at 100 Hz.

## PC software

```
cd host
. .venv/bin/activate        # Windows: .venv\Scripts\activate
pytest                      # runs against the simulated board, about 1 minute

# against the real firmware in the simulator (Linux):
REDLED_SIMBRIDGE=../firmware/test/build/simbridge REDLED_ELF=../firmware/build/redled.elf pytest
python -m redled            # GUI
python -m redled.cli SIM --start
```

| module | |
|---|---|
| `protocol.py` | line parser, commands, the firmware's timing model |
| `link.py` | port listing, opening without DTR pulse, automatic speed detection |
| `board.py` | the connection: reader thread, state, supervision, recording |
| `recorder.py` | CSV + JSON files |
| `calibrate.py` | clock measurement (least-squares fit) |
| `sim.py` | simulated board, incl. clock error and the serial garbling it causes |
| `gui.py` | Tkinter GUI |
| `cli.py` | command line |

Keep the code Python 3.8 compatible (Windows 7): no `match`, no `list[int]`
style annotations, no `str.removeprefix`. CI runs the tests on 3.8 and 3.12.

`SIM` as the port name gives a simulated board; `SIM:1.03` simulates a chip
whose clock is 3 % fast (the automatic speed detection and the calibration can
be tried with it).

## Executables

Windows (on Windows, with 32-bit Python 3.8 for Windows 7 support):

```
cd host
py -3.8-32 -m venv .venv-build
.venv-build\Scripts\activate
packaging\build_windows.bat      -> dist\RedLED.exe, dist\redled-cli.exe
```

Linux: `sh host/packaging/build_linux.sh` -> `dist/RedLED`, `dist/redled-cli`.

PyInstaller is pinned to 5.13.2 (`packaging/requirements-build.txt`).

## Continuous integration and releases

`.github/workflows/ci.yml` builds and tests the firmware (including the
simulator tests), runs the Python tests on 3.8 and 3.12, and builds the
Windows and Linux executables on every push. Pushing a tag such as `v1.0.0`
creates a GitHub release with `RedLED.exe`, `redled-cli.exe`, the Linux
binaries and `redled.hex` attached.

## Changing the protocol

Change `firmware/src/main.c`, `host/redled/protocol.py`, `host/redled/sim.py`
and `docs/protocol.md` together, raise `FW_VERSION`, and extend both test
suites.
