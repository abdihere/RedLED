/*
 * settings.h - settings kept in EEPROM.
 *
 * Fixed addresses (the flash scripts write addresses 0 and 1):
 *   0x00      OSCCAL value for 8 MHz, copied from the chip's factory
 *             calibration row when flashing
 *   0x01      the same value inverted; OSCCAL is loaded only if they match,
 *             so leftovers from older firmware are never used as calibration
 *   0x02      layout marker (EE_MAGIC)
 *   0x03      frequency, Hz
 *   0x04      brightness level
 *   0x05      flags: bit0 centre sequence, bit1 panel lock, bit2 running,
 *             bit3 display mode (1 = Hz)
 *   0x06-0x09 measured CPU clock, Hz (uint32, little endian)
 */
#ifndef REDLED_SETTINGS_H
#define REDLED_SETTINGS_H

#include <stdint.h>

#define EE_OSCCAL   ((uint8_t *)0x00)
#define EE_OSCCAL_N ((uint8_t *)0x01)
#define EE_MAGIC_A  ((uint8_t *)0x02)
#define EE_HZ       ((uint8_t *)0x03)
#define EE_LEVEL    ((uint8_t *)0x04)
#define EE_FLAGS    ((uint8_t *)0x05)
#define EE_CLOCK    ((uint32_t *)0x06)
#define EE_MAGIC    0x6A

#define F_CENTRE    0x01
#define F_LOCK      0x02
#define F_RUN       0x04
#define F_HZMODE    0x08

typedef struct {
    uint8_t hz;
    uint8_t level;
    uint8_t flags;
    uint32_t clock;
} settings_t;

void settings_load_osccal(void);
void settings_load(settings_t *s);
void settings_defaults(settings_t *s);
void settings_save_values(const settings_t *s);   /* hz + level */
void settings_save_flags(const settings_t *s);
void settings_save_clock(const settings_t *s);
void settings_save_all(const settings_t *s);

#endif
