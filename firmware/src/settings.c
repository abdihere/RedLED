/*
 * settings.c - EEPROM storage. Every field is range-checked on load, so a
 * half-written or empty EEPROM falls back to the defaults field by field.
 */
#include <avr/io.h>
#include <avr/eeprom.h>
#include "config.h"
#include "settings.h"

void settings_load_osccal(void)
{
    uint8_t cal = eeprom_read_byte(EE_OSCCAL);
    uint8_t inv = eeprom_read_byte(EE_OSCCAL_N);
    if ((uint8_t)(cal + inv) == 0xFF) OSCCAL = cal;     /* inv is the inverse of cal */
}

void settings_defaults(settings_t *s)
{
    s->hz = DEFAULT_HZ;
    s->level = DEFAULT_LEVEL;
    s->flags = F_RUN | F_HZMODE;
    s->clock = DEFAULT_CLOCK;
}

void settings_load(settings_t *s)
{
    settings_defaults(s);
    if (eeprom_read_byte(EE_MAGIC_A) != EE_MAGIC) return;
    uint8_t hz = eeprom_read_byte(EE_HZ);
    uint8_t level = eeprom_read_byte(EE_LEVEL);
    uint8_t flags = eeprom_read_byte(EE_FLAGS);
    uint32_t clock = eeprom_read_dword(EE_CLOCK);
    if (hz >= HZ_MIN && hz <= HZ_MAX) s->hz = hz;
    if (level >= LEVEL_MIN && level <= LEVEL_MAX) s->level = level;
    if (!(flags & 0xF0)) s->flags = flags;
    if (clock >= CLOCK_MIN && clock <= CLOCK_MAX) s->clock = clock;
}

static void mark(void) { eeprom_update_byte(EE_MAGIC_A, EE_MAGIC); }

void settings_save_values(const settings_t *s)
{
    eeprom_update_byte(EE_HZ, s->hz);
    eeprom_update_byte(EE_LEVEL, s->level);
    mark();
}

void settings_save_flags(const settings_t *s)
{
    eeprom_update_byte(EE_FLAGS, s->flags);
    mark();
}

void settings_save_clock(const settings_t *s)
{
    eeprom_update_dword(EE_CLOCK, s->clock);
    mark();
}

void settings_save_all(const settings_t *s)
{
    settings_save_values(s);
    settings_save_flags(s);
    settings_save_clock(s);
}
