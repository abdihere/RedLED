/*
 * uart.c - interrupt-driven serial port.
 *
 * Transmit: 256-byte ring buffer fed by whole lines. A line is built in a
 * small per-context scratch buffer (main loop or interrupt) and queued
 * atomically, so lines from the edge interrupt never split a line from the
 * main loop, and a full buffer drops a complete line instead of a few bytes.
 */
#include <avr/io.h>
#include <avr/interrupt.h>
#include <util/atomic.h>
#include "config.h"
#include "uart.h"

#define TXB 256                  /* must be 256: the indices wrap as uint8_t */
static volatile uint8_t txb[TXB];
static volatile uint8_t txh, txt;
static volatile uint16_t dropped;

#define LINE_MAX 48
typedef struct { char buf[LINE_MAX]; uint8_t n; uint8_t bad; } line_t;
static line_t line_main, line_isr;

/* pick the scratch line for the current context: interrupts disabled = ISR */
static line_t *cur(void)
{
    return (SREG & (1 << SREG_I)) ? &line_main : &line_isr;
}

void uart_init(uint32_t fclk)
{
    /* U2X: baud = fclk / (8 (UBRR + 1)); round to nearest */
    uint16_t ubrr = (uint16_t)((fclk + 4UL * BAUD) / (8UL * BAUD)) - 1;
    UBRRH = (ubrr >> 8) & 0x0F;
    UBRRL = ubrr & 0xFF;
    UCSRA = (1 << U2X);
    UCSRC = (1 << URSEL) | (1 << UCSZ1) | (1 << UCSZ0);
    UCSRB = (1 << TXEN) | (1 << RXEN) | (1 << RXCIE);
}

void msg_begin(char tag)
{
    line_t *l = cur();
    l->n = 0;
    l->bad = 0;
    msg_char(tag);
}

void msg_char(char c)
{
    line_t *l = cur();
    if (l->n < LINE_MAX - 1) l->buf[l->n++] = c; else l->bad = 1;
}

void msg_u32(uint32_t v)
{
    char d[10];
    uint8_t nd = 0;
    do { d[nd++] = '0' + (v % 10); v /= 10; } while (v);
    while (nd) msg_char(d[--nd]);
}

void msg_end(void)
{
    line_t *l = cur();
    msg_char('\n');
    if (l->bad) { dropped++; return; }
    ATOMIC_BLOCK(ATOMIC_RESTORESTATE) {
        uint8_t used = (uint8_t)(txh - txt);
        if (used + l->n >= TXB) {
            dropped++;
        } else {
            for (uint8_t i = 0; i < l->n; i++) {
                txb[txh] = l->buf[i];
                txh++;
            }
            UCSRB |= (1 << UDRIE);
        }
    }
}

void say(char tag)              { msg_begin(tag); msg_end(); }
void say_n(char tag, uint32_t v){ msg_begin(tag); msg_u32(v); msg_end(); }

uint16_t uart_dropped(void)
{
    uint16_t d;
    ATOMIC_BLOCK(ATOMIC_RESTORESTATE) { d = dropped; }
    return d;
}

ISR(USART_UDRE_vect)
{
    if (txt != txh) {
        UDR = txb[txt];
        txt++;
    } else {
        UCSRB &= ~(1 << UDRIE);
    }
}

/* ---------- receive ---------- */
volatile uint8_t cmd_ready;
char cmd_buf[CMD_MAX];
uint8_t cmd_len;

static char rxb[CMD_MAX];
static uint8_t rxn, rxbad;

ISR(USART_RXC_vect)
{
    uint8_t status = UCSRA;
    uint8_t ch = UDR;
    if (status & ((1 << FE) | (1 << DOR))) rxbad = 1;   /* framing / overrun: drop the line */
    if (ch == '\n' || ch == '\r') {
        if (rxn && !rxbad && !cmd_ready) {
            for (uint8_t i = 0; i < rxn; i++) cmd_buf[i] = rxb[i];
            cmd_len = rxn;
            cmd_ready = 1;
        }
        rxn = 0;
        rxbad = 0;
        return;
    }
    if (rxn < CMD_MAX) rxb[rxn++] = ch; else rxbad = 1;
}

void cmd_done(void)
{
    cmd_ready = 0;
}
