/*
 * stim.h - the flicker (Timer1 / OC1B) and the brightness PWM (Timer2 / OC2).
 */
#ifndef REDLED_STIM_H
#define REDLED_STIM_H

#include <stdint.h>

void stim_init(void);
void stim_set_clock(uint32_t fclk);     /* measured CPU clock, Hz */
void stim_set_hz(uint8_t hz);           /* glitch-free: takes effect at the next edge */
void stim_set_level(uint8_t level);
void stim_start(void);                  /* restarts the cycle counter at 0 */
void stim_stop(void);                   /* LEDs off */
uint8_t stim_running(void);
uint16_t stim_cycles(void);             /* rising edges since the last start (wraps) */

#endif
