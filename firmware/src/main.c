/*
 * redled firmware 6 - flicker LED stimulator, ATmega8A @ 8 MHz internal RC.
 *
 * Front panel (same as the manufacturer firmware, plus a few additions):
 *   knob                 change the value shown (Hz or brightness)
 *   MODE short press     switch the display between Hz and brightness
 *   MODE hold 1.5 s      start / stop the stimulus (display shows OFF when stopped)
 *   CENTRE press         centre-LED sequence on / off
 *   MODE + CENTRE 3 s    unlock the panel after the PC locked it
 *
 * Serial protocol: see docs/protocol.md. Settings survive resets (EEPROM).
 */
#include <avr/io.h>
#include <avr/interrupt.h>
#include <avr/wdt.h>
#include <util/atomic.h>
#include "config.h"
#include "board.h"
#include "uart.h"
#include "display.h"
#include "stim.h"
#include "settings.h"

/* ---------- reset cause, captured before anything else runs ---------- */
uint8_t reset_flags __attribute__((section(".noinit")));
void early_init(void) __attribute__((naked, used, section(".init3")));
void early_init(void)
{
    reset_flags = MCUCSR;
    MCUCSR = 0;
    wdt_disable();
}

static char reset_cause(void)
{
    if (reset_flags & (1 << PORF))  return 'P';
    if (reset_flags & (1 << BORF))  return 'B';
    if (reset_flags & (1 << EXTRF)) return 'E';
    if (reset_flags & (1 << WDRF))  return 'W';
    return '?';
}

/* ---------- state ---------- */
static settings_t cfg;
static volatile uint8_t panel_locked;

static volatile uint16_t ms;                /* 1 ms tick, wraps every 65 s */
static uint16_t now(void)
{
    uint16_t t;
    ATOMIC_BLOCK(ATOMIC_RESTORESTATE) { t = ms; }
    return t;
}
#define AFTER(t) ((int16_t)(now() - (t)) >= 0)

/* buttons: debounced in the tick interrupt */
static volatile uint8_t btn_state;          /* bit0 MODE down, bit1 CENTRE down */
static uint8_t btn_cnt[2];

/* encoder */
static volatile int8_t enc_delta;
static volatile uint8_t enc_touched_locked;

/* ---------- interrupts ---------- */
ISR(TIMER0_OVF_vect)                        /* every 1 ms */
{
    TCNT0 += 131;                           /* 125 counts of 8 us */
    ms++;
    display_scan();

    uint8_t raw = (btn_mode_down() ? 1 : 0) | (btn_centre_down() ? 2 : 0);
    for (uint8_t i = 0; i < 2; i++) {
        uint8_t bit = 1 << i;
        if ((raw ^ btn_state) & bit) {
            if (++btn_cnt[i] >= DEBOUNCE_MS) { btn_state ^= bit; btn_cnt[i] = 0; }
        } else {
            btn_cnt[i] = 0;
        }
    }
}

ISR(INT0_vect)                              /* encoder A changed */
{
    if (panel_locked) { enc_touched_locked = 1; return; }
    uint8_t a = (PIND >> ENC_A_BIT) & 1, b = (PIND >> ENC_B_BIT) & 1;
    if (a != b) enc_delta++; else enc_delta--;
}

/* ---------- random interval for the centre LED ---------- */
static uint16_t rng = 0xACE1;
static uint16_t rnd(void)
{
    rng ^= rng << 7;
    rng ^= rng >> 9;
    rng ^= rng << 8;
    return rng;
}
static uint16_t centre_interval_ms(void)
{
    return (CENTRE_MIN_S + rnd() % (CENTRE_MAX_S - CENTRE_MIN_S + 1)) * 1000U;
}

/* ---------- display ---------- */
static uint16_t show_value_until, message_until;
static uint8_t message[3];
static uint8_t showing_value, showing_message;

static void show_message(uint8_t g0, uint8_t g1, uint8_t g2)
{
    message[0] = g0; message[1] = g1; message[2] = g2;
    message_until = now() + MESSAGE_MS;
    showing_message = 1;
}

static void show_value_briefly(void)
{
    show_value_until = now() + SHOW_VALUE_MS;
    showing_value = 1;
}

static void display_task(void)
{
    if (showing_message && AFTER(message_until)) showing_message = 0;
    if (showing_value && AFTER(show_value_until)) showing_value = 0;
    uint8_t hz_mode = (cfg.flags & F_HZMODE) != 0;
    mode_leds(hz_mode);
    if (showing_message)
        display_glyphs(message[0], message[1], message[2]);
    else if (!stim_running() && !showing_value)
        display_glyphs(G_O, G_F, G_F);
    else
        display_number(hz_mode ? cfg.hz : cfg.level * 2);
}

/* ---------- settings changes (from the PC or the panel) ---------- */
static uint8_t values_dirty;
static uint16_t values_changed_at;

static void set_hz(uint8_t hz)
{
    cfg.hz = hz;
    stim_set_hz(hz);
    values_dirty = 1;
    values_changed_at = now();
    say_n('H', hz);
}

static void set_level(uint8_t level)
{
    cfg.level = level;
    stim_set_level(level);
    values_dirty = 1;
    values_changed_at = now();
    say_n('L', level);
}

static void set_flag(uint8_t flag, uint8_t on)
{
    if (on) cfg.flags |= flag; else cfg.flags &= ~flag;
    settings_save_flags(&cfg);
}

static uint8_t centre_pulse_on;
static uint16_t centre_next, centre_end;

static void set_centre(uint8_t on)
{
    set_flag(F_CENTRE, on);
    if (on) {
        rng ^= now();
        centre_next = now() + centre_interval_ms();
    } else if (centre_pulse_on) {
        centre_led(0);
        centre_pulse_on = 0;
        say_n('P', 0);
    }
    say_n('C', on);
}

static void set_lock(uint8_t on)
{
    set_flag(F_LOCK, on);
    panel_locked = on;
    say_n('K', on);
}

static void set_mode(uint8_t hz_mode)
{
    set_flag(F_HZMODE, hz_mode);
    say_n('M', hz_mode);
}

static void set_run(uint8_t on)
{
    if (on && !stim_running()) stim_start();
    if (!on && stim_running()) stim_stop();
    set_flag(F_RUN, on);
    say_n('S', on);
}

static void set_clock(uint32_t hz)
{
    cfg.clock = hz;
    stim_set_clock(hz);
    settings_save_clock(&cfg);
    say_n('T', hz);
}

static void send_status(void)
{
    msg_begin('Q');
    msg_char(','); msg_char('V'); msg_u32(FW_VERSION);
    msg_char(','); msg_char('H'); msg_u32(cfg.hz);
    msg_char(','); msg_char('L'); msg_u32(cfg.level);
    msg_char(','); msg_char('M'); msg_u32((cfg.flags & F_HZMODE) ? 1 : 0);
    msg_char(','); msg_char('C'); msg_u32((cfg.flags & F_CENTRE) ? 1 : 0);
    msg_char(','); msg_char('K'); msg_u32((cfg.flags & F_LOCK) ? 1 : 0);
    msg_char(','); msg_char('S'); msg_u32(stim_running());
    msg_char(','); msg_char('N'); msg_u32(stim_cycles());
    msg_char(','); msg_char('T'); msg_u32(cfg.clock);
    msg_char(','); msg_char('O'); msg_u32(uart_dropped());
    msg_end();
}

/* ---------- commands from the PC ---------- */
static void reject(char c)
{
    msg_begin('X');
    msg_char(',');
    msg_char((c >= ' ' && c <= '~') ? c : '?');
    msg_end();
}

static void handle_cmd(void)
{
    char c = cmd_buf[0];
    uint32_t v = 0;
    uint8_t nd = 0, ok = 1;
    for (uint8_t i = 1; i < cmd_len; i++) {
        char ch = cmd_buf[i];
        if (ch >= '0' && ch <= '9' && nd < 9) { v = v * 10 + (ch - '0'); nd++; }
        else ok = 0;
    }
    uint8_t num = ok && nd;
    uint8_t bit = num && v <= 1;

    switch (c) {
    case '?': if (cmd_len == 1) send_status(); else reject(c); break;
    case 'H': if (num && v >= HZ_MIN && v <= HZ_MAX) set_hz(v); else reject(c); break;
    case 'L': if (num && v >= LEVEL_MIN && v <= LEVEL_MAX) set_level(v); else reject(c); break;
    case 'C': if (bit) set_centre(v); else reject(c); break;
    case 'K': if (bit) set_lock(v); else reject(c); break;
    case 'M': if (bit) set_mode(v); else reject(c); break;
    case 'S': if (bit) set_run(v); else reject(c); break;
    case 'T': if (num && v >= CLOCK_MIN && v <= CLOCK_MAX) set_clock(v); else reject(c); break;
    case 'Z':
        if (cmd_len != 1) { reject(c); break; }
        set_lock(0);
        set_centre(0);
        set_mode(1);
        set_level(DEFAULT_LEVEL);
        set_hz(DEFAULT_HZ);
        set_run(1);
        send_status();
        break;
    default: reject(c);
    }
    cmd_done();
}

/* ---------- panel ---------- */
static uint8_t btn_prev;
static uint16_t mode_down_at, both_down_at;
static uint8_t mode_long_done, both_done, both_active;

static void locked_feedback(void) { show_message(G_L, G_O, G_C); }

static void panel_task(void)
{
    int8_t d;
    ATOMIC_BLOCK(ATOMIC_RESTORESTATE) { d = enc_delta; enc_delta = 0; }
    if (enc_touched_locked) { enc_touched_locked = 0; locked_feedback(); }
    if (d) {
        if (cfg.flags & F_HZMODE) {
            int16_t v = (int16_t)cfg.hz + d;
            if (v < HZ_MIN) v = HZ_MIN;
            if (v > HZ_MAX) v = HZ_MAX;
            if (v != cfg.hz) set_hz((uint8_t)v);
        } else {
            int16_t v = (int16_t)cfg.level + d;
            if (v < LEVEL_MIN) v = LEVEL_MIN;
            if (v > LEVEL_MAX) v = LEVEL_MAX;
            if (v != cfg.level) set_level((uint8_t)v);
        }
        show_value_briefly();
    }

    uint8_t b = btn_state;
    uint8_t pressed = b & ~btn_prev, released = ~b & btn_prev;
    btn_prev = b;

    if (pressed & 1) { mode_down_at = now(); mode_long_done = 0; }

    /* MODE + CENTRE held: unlock */
    if ((b & 3) == 3) {
        if (!both_active) {
            both_active = 1;
            both_done = 0;
            both_down_at = now();
            mode_long_done = 1;     /* this MODE press belongs to the combination */
        }
        if (!both_done && (uint16_t)(now() - both_down_at) >= UNLOCK_HOLD_MS) {
            both_done = 1;
            if (panel_locked) { set_lock(0); show_message(G_U, G_N, G_L); }
        }
    } else if ((b & 3) == 0) {
        both_active = 0;
    }

    if (pressed & 2) {
        if (panel_locked) locked_feedback();
        else if (!(b & 1)) set_centre(!(cfg.flags & F_CENTRE));
    }
    if ((b & 1) && !(b & 2) && !mode_long_done && !both_active
            && (uint16_t)(now() - mode_down_at) >= LONG_PRESS_MS) {
        mode_long_done = 1;
        if (panel_locked) locked_feedback();
        else set_run(!stim_running());
    }
    if (released & 1) {
        if (!mode_long_done && !both_active) {
            if (panel_locked) locked_feedback();
            else { set_mode(!(cfg.flags & F_HZMODE)); show_value_briefly(); }
        }
    }
}

/* ---------- centre LED sequence ---------- */
static void centre_task(void)
{
    if (!(cfg.flags & F_CENTRE)) return;
    if (!centre_pulse_on && AFTER(centre_next)) {
        centre_led(1);
        centre_pulse_on = 1;
        centre_end = now() + CENTRE_PULSE_MS;
        say_n('P', 1);
    } else if (centre_pulse_on && AFTER(centre_end)) {
        centre_led(0);
        centre_pulse_on = 0;
        say_n('P', 0);
        centre_next = now() + centre_interval_ms();
    }
}

static void save_task(void)
{
    if (values_dirty && (uint16_t)(now() - values_changed_at) >= SAVE_DELAY_MS) {
        values_dirty = 0;
        settings_save_values(&cfg);
    }
}

int main(void)
{
    settings_load_osccal();             /* must come before the UART is set up */
    settings_load(&cfg);
    panel_locked = (cfg.flags & F_LOCK) != 0;

    board_init_io();

    /* Timer0: 1 ms tick (clk/64, 125 counts) */
    TCCR0 = (1 << CS01) | (1 << CS00);
    TCNT0 = 131;
    TIMSK |= (1 << TOIE0);

    stim_init();
    stim_set_level(cfg.level);
    stim_set_clock(cfg.clock);          /* also sets the frequency */
    stim_set_hz(cfg.hz);

    uart_init(cfg.clock);

    MCUCR = (1 << ISC00);               /* INT0 on any change */
    GIFR = (1 << INTF0);
    GICR |= (1 << INT0);

    ACSR = (1 << ACD);                  /* analog comparator off */

    sei();

    msg_begin('R'); msg_char(','); msg_char(reset_cause()); msg_end();
    say_n('V', FW_VERSION);
    if (cfg.flags & F_RUN) stim_start();
    if (cfg.flags & F_CENTRE) centre_next = now() + centre_interval_ms();
    send_status();

    wdt_enable(WDTO_1S);

    for (;;) {
        wdt_reset();
        if (cmd_ready) handle_cmd();
        panel_task();
        centre_task();
        save_task();
        display_task();
    }
}
