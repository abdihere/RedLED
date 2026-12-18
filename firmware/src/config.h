/*
 * config.h - build-time settings for the redled firmware.
 */
#ifndef REDLED_CONFIG_H
#define REDLED_CONFIG_H

#define FW_VERSION      6           /* reported as V6; protocol version is the same number */

/* The ATmega8A runs on its internal RC oscillator (lfuse 0xE4 / 0x24).
 * F_CPU is the nominal value; the real clock is measured by the PC
 * (clock calibration) and stored in EEPROM. */
#ifndef F_CPU
#define F_CPU           8000000UL
#endif

#define BAUD            38400UL     /* 8N1, U2X */

/* stimulus limits */
#define HZ_MIN          1
#define HZ_MAX          100
#define LEVEL_MIN       1           /* brightness level; the display shows level x 2 (%) */
#define LEVEL_MAX       50

/* factory defaults (also used when the EEPROM is empty) */
#define DEFAULT_HZ      40
#define DEFAULT_LEVEL   25
#define DEFAULT_CLOCK   8000000UL
#define CLOCK_MIN       7000000UL   /* accepted range for a measured clock */
#define CLOCK_MAX       9000000UL

/* timing, in 1 ms ticks */
#define SAVE_DELAY_MS       2000    /* save Hz/brightness this long after the last change */
#define LONG_PRESS_MS       1500    /* hold MODE this long: start/stop the stimulus */
#define UNLOCK_HOLD_MS      3000    /* hold MODE + CENTRE this long: unlock the panel */
#define DEBOUNCE_MS         20
#define SHOW_VALUE_MS       2000    /* show the value after a knob turn while stopped */
#define MESSAGE_MS          1000    /* "LOC" / "UnL" messages */
#define CENTRE_PULSE_MS     250     /* centre LED on-time */
#define CENTRE_MIN_S        5       /* centre LED interval: random whole seconds */
#define CENTRE_MAX_S        9

#endif
