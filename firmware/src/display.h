/*
 * display.h - 3-digit 7-segment display, multiplexed from the 1 ms tick.
 */
#ifndef REDLED_DISPLAY_H
#define REDLED_DISPLAY_H

#include <stdint.h>

/* glyph codes: 0-9 are digits */
enum { G_BLANK = 10, G_DASH, G_F, G_O, G_L, G_C, G_U, G_N };

void display_number(uint8_t value);                  /* right-aligned, no leading zeros */
void display_glyphs(uint8_t g0, uint8_t g1, uint8_t g2);
void display_scan(void);                             /* call every 1 ms (from the tick ISR) */

#endif
