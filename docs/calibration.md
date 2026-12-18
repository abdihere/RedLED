# Clock calibration

## Why

The board has no crystal. Its RC oscillator was measured on one board running
at 8.20 MHz instead of 8.00 MHz (2.5 % fast), so with the old firmware a
"40 Hz" setting produced 38.98 Hz and the serial link was on the edge of
failing. The factory calibration that the flash script installs brings the
chip close to 8 MHz (the datasheet allows ±3 %); that is enough for the serial
link but not for the stimulus.

Firmware 6 computes every flicker period from a clock value stored in its
EEPROM. Store the chip's real clock there and every frequency is exact.

## How

In RedLED Control: *Board > Calibrate clock...*, press *Start measuring*
(60 s), then *Store on board*. From the command line:

```
redled-cli COM3 --calibrate 60
```

The stimulus must run during the measurement (it is started if needed). The
program fits a straight line through the arrival times of all rising-edge
markers against their cycle numbers (2400 points at 40 Hz in 60 s), which
averages out the USB latency. From the measured frequency and the timer
period the firmware used, it gets the chip's real clock:

```
real clock = measured Hz x 2 x timer divider x half-period ticks
```

and stores it with the `T` command. The change takes effect at the next
flicker edge.

## Accuracy

- The result is as accurate as the PC's clock, typically 0.002-0.005 %
  (20-50 ppm).
- Measuring for 60 s gives a statistical error well below that.
- The RC oscillator drifts with temperature and supply voltage. Calibrate
  after the board has been on for 10 minutes, in the room where it is used,
  and repeat if the room temperature changes a lot.
- The measured frequency is shown live in the monitor; if it drifts away from
  the set value by more than you accept, calibrate again.

## Checking

After storing, measure again: the result should be within 20 ppm and the GUI
reports that nothing needs to change. The stored clock is shown in the
monitor and in every status line (`T` value) and written to the recording.

## Resetting

*Board > Factory defaults* keeps the clock calibration. To remove it, send
`T8000000` (the nominal clock) from the command line.
