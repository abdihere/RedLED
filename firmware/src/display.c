/*
 * display.c - 3-digit 7-segment display (common anode, segments active low).
 *
 * One digit per 1 ms tick, so the whole display refreshes at 333 Hz
 * (the manufacturer firmware used 66 Hz, which is visible as flicker).
 */
#include <avr/io.h>
#include <avr/pgmspace.h>
#include <util/atomic.h>
#include "board.h"
#include "display.h"

/* bit 0..6 = segments a..g, 1 = lit */
static const uint8_t glyph[] PROGMEM = {
    0x3F, 0x06, 0x5B, 0x4F, 0x66, 0x6D, 0x7D, 0x07, 0x7F, 0x6F,  /* 0-9 */
    0x00,   /* blank */
    0x40,   /* - */
    0x71,   /* F */
    0x3F,   /* O */
    0x38,   /* L */
    0x39,   /* C */
    0x3E,   /* U */
    0x54,   /* n */
};

static volatile uint8_t shown[3] = {G_BLANK, G_BLANK, G_BLANK};
static uint8_t digit;

void display_glyphs(uint8_t g0, uint8_t g1, uint8_t g2)
{
    ATOMIC_BLOCK(ATOMIC_RESTORESTATE) {
        shown[0] = g0;
        shown[1] = g1;
        shown[2] = g2;
    }
}

void display_number(uint8_t v)
{
    uint8_t h = v / 100, t = (v / 10) % 10, o = v % 10;
    display_glyphs(h ? h : G_BLANK, (h || t) ? t : G_BLANK, o);
}

#define SEG(port, bit, on) do { if (on) (port) &= ~(1 << (bit)); else (port) |= (1 << (bit)); } while (0)

void display_scan(void)
{
    /* all digits off while the segments change */
    PORTB |= (1 << PB6) | (1 << PB7);
    PORTD |= (1 << PD5);

    if (++digit > 2) digit = 0;
    uint8_t s = pgm_read_byte(&glyph[shown[digit]]);

    SEG(PORTC, PC4, s & 0x01);  /* a */
    SEG(PORTC, PC5, s & 0x02);  /* b */
    SEG(PORTC, PC1, s & 0x04);  /* c */
    SEG(PORTC, PC0, s & 0x08);  /* d */
    SEG(PORTB, PB1, s & 0x10);  /* e */
    SEG(PORTC, PC3, s & 0x20);  /* f */
    SEG(PORTC, PC2, s & 0x40);  /* g */

    if (digit == 0) PORTB &= ~(1 << PB6);
    else if (digit == 1) PORTB &= ~(1 << PB7);
    else PORTD &= ~(1 << PD5);
}
