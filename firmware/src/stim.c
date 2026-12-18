/*
 * stim.c - flicker and brightness.
 *
 * Flicker: Timer1 in CTC mode (TOP = OCR1A). OC1B toggles when the counter
 * wraps to 0 (OCR1B = 0), giving a 50 % square wave of period 2 (OCR1A + 1)
 * timer ticks. The same compare event raises TIMER1_COMPB, which reports the
 * edge ("U<cycle>" rising, "D" falling) and loads a pending period, so a
 * frequency change never produces a short or long half-cycle.
 *
 * The period is computed from the measured CPU clock (stim_set_clock), so the
 * output frequency is exact even though the RC oscillator is not.
 *
 * Brightness: Timer2 fast PWM on OC2, inverted (set on compare, clear at
 * bottom), OCR2 = level * 5, as in the manufacturer firmware. Stopping the
 * stimulus disconnects both outputs and holds PB2 low and PB3 high.
 */
#include <avr/io.h>
#include <avr/interrupt.h>
#include <util/atomic.h>
#include "config.h"
#include "board.h"
#include "uart.h"
#include "stim.h"

static uint32_t clock_hz = DEFAULT_CLOCK;
static uint8_t cur_hz = DEFAULT_HZ, cur_level = DEFAULT_LEVEL;
static volatile uint8_t running;
static volatile uint16_t cycles;

/* period waiting to be loaded at the next edge */
static volatile uint16_t pend_top;
static volatile uint8_t pend_cs, pend;

#define CS_DIV8   (1 << CS11)
#define CS_DIV64  ((1 << CS11) | (1 << CS10))

static void period_for(uint8_t hz, uint16_t *top, uint8_t *cs)
{
    /* half period in timer ticks, rounded: N = fclk / (2 * div * hz) */
    uint16_t div = (hz >= 8) ? 8 : 64;
    uint32_t den = 2UL * div * hz;
    uint32_t n = (clock_hz + den / 2) / den;
    if (n < 2) n = 2;
    if (n > 65536UL) n = 65536UL;
    *top = (uint16_t)(n - 1);
    *cs = (div == 8) ? CS_DIV8 : CS_DIV64;
}

ISR(TIMER1_COMPB_vect)
{
    /* OC1B has already toggled; the pin shows the new level */
    if (PINB & (1 << FLICKER_BIT)) {
        cycles++;
        msg_begin('U');
        msg_u32(cycles);
        msg_end();
    } else {
        say('D');
    }
    if (pend) {
        OCR1A = pend_top;
        TCCR1B = (1 << WGM12) | pend_cs;
        pend = 0;
    }
}

static void pwm_on(void)
{
    OCR2 = cur_level * 5;
    TCCR2 = (1 << WGM21) | (1 << WGM20) | (1 << COM21) | (1 << COM20) | (1 << CS21) | (1 << CS20);
}

static void pwm_off(void)
{
    TCCR2 = (1 << WGM21) | (1 << WGM20) | (1 << CS21) | (1 << CS20);   /* OC2 disconnected */
    PORTB |= (1 << PWM_BIT);                                           /* inverted PWM: high = off */
}

void stim_init(void)
{
    TCCR1A = 0;
    TCCR1B = (1 << WGM12);      /* CTC, stopped */
    OCR1B = 0;
    TIMSK &= ~(1 << OCIE1B);
    PORTB &= ~(1 << FLICKER_BIT);
    pwm_off();
}

void stim_set_clock(uint32_t fclk)
{
    clock_hz = fclk;
    stim_set_hz(cur_hz);
}

void stim_set_hz(uint8_t hz)
{
    uint16_t top;
    uint8_t cs;
    cur_hz = hz;
    period_for(hz, &top, &cs);
    ATOMIC_BLOCK(ATOMIC_RESTORESTATE) {
        if (running) {
            pend_top = top;
            pend_cs = cs;
            pend = 1;
        } else {
            OCR1A = top;
            TCCR1B = (1 << WGM12);
            pend_cs = cs;
        }
    }
}

void stim_set_level(uint8_t level)
{
    cur_level = level;
    if (running) OCR2 = level * 5;      /* double-buffered: changes at the next PWM cycle */
}

void stim_start(void)
{
    uint16_t top;
    uint8_t cs;
    period_for(cur_hz, &top, &cs);
    ATOMIC_BLOCK(ATOMIC_RESTORESTATE) {
        TCCR1B = (1 << WGM12);                      /* stop the timer */
        OCR1A = top;
        OCR1B = 0;
        TCCR1A = (1 << COM1B1);                     /* "clear on match" ... */
        TCCR1A = (1 << COM1B1) | (1 << FOC1B);      /* ... forced now: OC1B = 0 */
        TCCR1A = (1 << COM1B0);                     /* then toggle on match */
        TCNT1 = top - 1;                            /* first rising edge 2 ticks from now */
        cycles = 0;
        pend = 0;
        TIFR = (1 << OCF1B);
        TIMSK |= (1 << OCIE1B);
        running = 1;
        TCCR1B = (1 << WGM12) | cs;                 /* go */
    }
    pwm_on();
}

void stim_stop(void)
{
    ATOMIC_BLOCK(ATOMIC_RESTORESTATE) {
        TCCR1B = (1 << WGM12);                      /* timer stopped */
        TIMSK &= ~(1 << OCIE1B);
        TCCR1A = 0;                                 /* OC1B disconnected */
        PORTB &= ~(1 << FLICKER_BIT);
        running = 0;
        pend = 0;
    }
    pwm_off();
}

uint8_t stim_running(void) { return running; }

uint16_t stim_cycles(void)
{
    uint16_t c;
    ATOMIC_BLOCK(ATOMIC_RESTORESTATE) { c = cycles; }
    return c;
}
