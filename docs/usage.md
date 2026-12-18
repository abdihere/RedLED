# Using the stimulator

## RedLED Control (GUI)

**Connecting.** Pick the board's port (the list marks USB-serial chips) and
press *Connect*. The program asks the board for its status at the normal
speed (38400 baud); if the replies are garbled, because the chip's clock is
off, it tries the neighbouring speeds and uses the middle of the range that
works. The status bar shows the port, speed and firmware version.

Connecting does not change anything on the board: the controls take the
board's current settings. Closing the program asks whether to stop the
stimulus; if you leave it running, the board keeps flickering on its own.

**Stimulus.**

| control | |
|---|---|
| Start / Stop | starts or stops the flicker. Starting restarts the cycle count at 1. |
| Stop after N min | timed run: the PC stops the stimulus when the time is up (the countdown is shown). |
| Frequency | 1-100 Hz, whole numbers. Takes effect at the next flicker edge. |
| Brightness | level 1-50, shown as 2-100 % as on the board's display. |
| Centre-LED sequence | the centre LED flashes for 250 ms every 5-9 s (random whole seconds). |
| Lock the front panel | the knob and buttons do nothing (the display shows LOC when touched). The lock is stored on the board and survives power cuts. |

**Monitor.** *Measured* is the flicker frequency computed from the board's
cycle-numbered edge markers over the last 3 s. The chart shows it for the last
5 minutes against the set value (dashed). Counters:

- **Resets**: the board restarted. The cause is shown (power, brown-out =
  supply dipped, reset pin, watchdog). The settings are restored and confirmed
  automatically; the flicker was interrupted, so exclude that epoch.
- **Stalls**: no flicker edge for 2.5 periods while it should run. If garbled
  serial data came at the same time it is reported as a link problem (the
  LEDs may still have flickered).
- **Lost markers**: gaps in the cycle numbers, i.e. markers lost on the serial
  line. The flicker itself was not affected.
- **Garbled lines**: serial lines that were damaged. They are logged, never
  taken as markers.

Alarms appear in a red bar with a beep until you press *Acknowledge*.

If the clock is not calibrated the monitor says so; run *Board > Calibrate
clock* once (see [calibration.md](calibration.md)).

**Recording.** Choose a folder, enter the subject and a note, press *Start
recording*. Every flicker edge, setting change, alarm and marker is written to
a CSV file, and the session details to a JSON file next to it
([data-format.md](data-format.md)). *Add marker* (or F2 anywhere in the
window) writes a marker with the text typed in the marker field.

**Menu.** *File > Open recordings folder*; *Board > Calibrate clock*, *Read
status*, *Factory defaults* (40 Hz, brightness 50 %, panel unlocked, running;
the clock calibration is kept).

## Command line (redled-cli)

```
redled-cli --list                              serial ports
redled-cli COM3                                connect, show status, interactive
redled-cli COM3 --hz 40 --level 25 --lock on --start --minutes 60 --log D:\data --subject M12
redled-cli /dev/ttyUSB0 --calibrate 60         measure and store the chip clock
redled-cli SIM --start                         simulated board
```

While it runs, type `hz 40`, `level 25`, `centre on`, `lock off`,
`start [minutes]`, `stop`, `mark some text`, `status`, `calibrate [seconds]`
or `quit`. Without a console (started from a script) it keeps running until
the timed run ends.

## Front panel (firmware 6)

| | |
|---|---|
| knob | changes the value on the display (Hz, or brightness %) |
| MODE, short press | switches the display between Hz (HERTZ LED) and brightness (LUMEN LED) |
| MODE, hold 1.5 s | start / stop the stimulus (display shows OFF when stopped) |
| CENTRE | centre-LED sequence on / off |
| MODE + CENTRE, hold 3 s | unlock a panel locked by the PC (display shows UnL) |

While stopped, turning the knob shows the value for 2 s. Frequency and
brightness are saved 2 s after the last change; the other settings at once.
After a power cut the board starts with the saved settings, running or
stopped as it was.
