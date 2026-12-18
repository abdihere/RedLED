/*
 * board.h - pin map of the redled board (ATmega8A).
 *
 * Taken from the manufacturer's firmware (redled 3.x). Check it against the
 * schematic before changing hardware.
 *
 *  PB0  out  HERTZ mode LED (1 = lit)
 *  PB1  out  display segment e (active low)
 *  PB2  out  OC1B  flicker output (square wave, 50 % duty)
 *  PB3  out  OC2   brightness PWM (inverted: low = LEDs on)
 *  PB4  out  LUMEN mode LED (1 = lit)
 *  PB5  --   centre LED; the original firmware drives it through the internal
 *            pull-up only (DDB5 = 0). Kept that way; see CENTRE_PUSH_PULL.
 *  PB6  out  digit 1 (hundreds) select, active low   (XTAL1 pin: no crystal possible)
 *  PB7  out  digit 2 (tens) select, active low       (XTAL2 pin)
 *  PC0  out  segment d      PC1  out  segment c      PC2  out  segment g
 *  PC3  out  segment f      PC4  out  segment a      PC5  out  segment b
 *  PD0  in   RXD  <- USB-serial bridge TX
 *  PD1  out  TXD  -> USB-serial bridge RX
 *  PD2  in   rotary encoder A (INT0), pull-up
 *  PD3  in   rotary encoder B, pull-up
 *  PD4  --   unused
 *  PD5  out  digit 3 (ones) select, active low
 *  PD6  in   CENTRE button, active low, pull-up
 *  PD7  in   MODE button, active low, pull-up
 */
#ifndef REDLED_BOARD_H
#define REDLED_BOARD_H

#include <avr/io.h>

/* 0 = exactly like the original (pull-up drive), 1 = drive PB5 as a normal output */
#ifndef CENTRE_PUSH_PULL
#define CENTRE_PUSH_PULL 0
#endif

#define FLICKER_BIT     PB2
#define PWM_BIT         PB3
#define LED_HZ_BIT      PB0
#define LED_LEVEL_BIT   PB4
#define CENTRE_BIT      PB5

#define BTN_MODE_BIT    PD7
#define BTN_CENTRE_BIT  PD6
#define ENC_A_BIT       PD2
#define ENC_B_BIT       PD3

static inline void board_init_io(void)
{
    DDRB  = (1 << PB7) | (1 << PB6) | (1 << PB4) | (1 << PB3) | (1 << PB2) | (1 << PB1) | (1 << PB0)
#if CENTRE_PUSH_PULL
          | (1 << PB5)
#endif
          ;
    PORTB = (1 << PB7) | (1 << PB6) | (1 << PB1) | (1 << PB3);   /* digits off, LEDs off */
    DDRC  = 0x3F;
    PORTC = 0x3F;                                                /* all segments off */
    DDRD  = (1 << PD5);
    PORTD = (1 << PD7) | (1 << PD6) | (1 << PD5) | (1 << PD3) | (1 << PD2) | (1 << PD0);
}

static inline uint8_t btn_mode_down(void)   { return !(PIND & (1 << BTN_MODE_BIT)); }
static inline uint8_t btn_centre_down(void) { return !(PIND & (1 << BTN_CENTRE_BIT)); }

static inline void centre_led(uint8_t on)
{
    if (on) PORTB |= (1 << CENTRE_BIT); else PORTB &= ~(1 << CENTRE_BIT);
}

static inline void mode_leds(uint8_t hz_mode)
{
    if (hz_mode) { PORTB |= (1 << LED_HZ_BIT); PORTB &= ~(1 << LED_LEVEL_BIT); }
    else         { PORTB &= ~(1 << LED_HZ_BIT); PORTB |= (1 << LED_LEVEL_BIT); }
}

#endif
