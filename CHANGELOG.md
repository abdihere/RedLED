# Changelog

## Firmware 6 / RedLED Control 1.0.0

First release.

### Firmware

- **Exact frequencies.** The 8 MHz factory oscillator calibration is loaded at
  boot (the chip itself only loads the 1 MHz value), and the flicker period is
  computed from the chip's measured clock stored in EEPROM.
- Frequency range 1-100 Hz; the timer divider switches below 8 Hz.
- Frequency changes take effect at the next edge: no short or long half-cycle.
- Start/stop of the stimulus (PC command or holding MODE); display shows OFF.
- Edge markers carry a cycle number (`U<n>`), so lost markers are detected.
- Status line includes version, cycle count, stored clock and dropped lines.
- Settings, panel lock, display mode and run state are kept in EEPROM; the
  lock survives resets (the knob could change the frequency right after a
  reset otherwise). MODE + CENTRE held 3 s unlocks the panel.
- Every restart is reported with its cause; brown-out reset at 4.0 V and a
  watchdog replace silent crashes.
- Serial lines are queued whole and dropped whole; commands with framing
  errors are ignored.
- Buttons debounced; display multiplexed at 333 Hz.
- Leading zeros blanked on the display; LOC / UnL messages for the lock.
- Code split into modules; simulator test suite (42 checks).

### PC software

- New GUI (RedLED Control) and command-line tool, Windows 7+ and Linux.
- Automatic serial speed detection; clear messages for wiring, old-firmware
  and no-answer cases.
- Marker timestamps per line.
- Garbled lines are logged as such and never taken as markers or resets.
- Recording to CSV + JSON with subject, note and user markers; timed runs;
  clock calibration; simulated board for testing.
