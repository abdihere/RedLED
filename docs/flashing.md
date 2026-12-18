# Flashing the firmware

You need an ISP programmer connected to the board's 6-pin programming header
(MOSI, MISO, SCK, RESET, VCC, GND), and **avrdude**. A USBasp is the simplest
programmer; an Arduino Uno running the *ArduinoISP* sketch also works
(programmer `stk500v1`, 19200 baud). Power the board from its own supply
while flashing.

The ready-made firmware is `firmware/prebuilt/redled.hex`.

## Install avrdude

- **Windows**: download avrdude from the avrdudes project's GitHub releases
  and put `avrdude.exe` (and `avrdude.conf` if included) on the PATH or next
  to `flash.bat`. A USBasp needs the WinUSB or libusbK driver, installed with
  Zadig.
- **Debian / Ubuntu**: `sudo apt install avrdude`
- **NixOS**: `nix-shell` in the repository root.

## 1. Fuses (once per chip)

```
firmware\scripts\fuses.bat usbasp                  (Windows)
sh firmware/scripts/fuses.sh -c usbasp             (Linux)
```

This sets lfuse 0x24 and hfuse 0xD1 (see [hardware.md](hardware.md#fuses)).
They only change brown-out detection and EEPROM preservation; the clock
setting (internal 8 MHz) is the same as before, so the chip cannot be locked
out by this step.

## 2. Flash

```
firmware\scripts\flash.bat usbasp                  (Windows, USBasp)
firmware\scripts\flash.bat stk500v1 COM5           (Windows, Arduino as ISP)
sh firmware/scripts/flash.sh -c usbasp             (Linux, USBasp)
sh firmware/scripts/flash.sh -c stk500v1 -P /dev/ttyACM0 -b 19200
```

The script

1. reads the chip's four factory oscillator calibration bytes (1, 2, 4 and
   8 MHz) and takes the 8 MHz one,
2. writes the firmware, and
3. stores that byte and its inverse in EEPROM addresses 0 and 1, where the
   firmware loads it into OSCCAL at every boot. (The chip itself only loads
   the 1 MHz value, which leaves it several percent off at 8 MHz.)

With hfuse 0xD1 the EEPROM keeps the settings and the clock calibration
through later firmware updates.

### By hand

```
avrdude -c usbasp -p m8 -U calibration:r:-:h        prints e.g. 0xa4,0xa7,0xa9,0x9d
avrdude -c usbasp -p m8 -U flash:w:redled.hex:i -U eeprom:w:0x9d,0x62:m
```

where `0x9d` is the fourth calibration byte and `0x62` is `0xFF - 0x9d`.

## 3. Check

Remove the programmer, connect the board over USB, start RedLED Control and
connect. The status bar should say *firmware 6*. The first time, calibrate the
clock ([calibration.md](calibration.md)).

If RedLED Control reports *"This board runs the older firmware 5"*, the
flashing did not happen.

## Building the firmware yourself

```
cd firmware
make            # build/redled.hex (needs avr-gcc and avr-libc)
make flash PROGRAMMER=usbasp
make test       # runs the firmware in the simavr simulator
```

See [development.md](development.md).
