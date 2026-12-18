/*
 * uart.h - interrupt-driven serial port, text lines.
 */
#ifndef REDLED_UART_H
#define REDLED_UART_H

#include <stdint.h>

#define CMD_MAX 16

void uart_init(uint32_t fclk);

/* Messages are queued whole or dropped whole (never half a line). */
void msg_begin(char tag);
void msg_char(char c);
void msg_u32(uint32_t v);
void msg_end(void);                     /* adds '\n' and queues the line */

void say(char tag);                     /* "X\n" */
void say_n(char tag, uint32_t v);       /* "X123\n" */

uint16_t uart_dropped(void);            /* lines dropped because the buffer was full */

/* A received line (without the newline) is copied here; cmd_ready is set
 * until the main loop calls cmd_done(). */
extern volatile uint8_t cmd_ready;
extern char cmd_buf[CMD_MAX];
extern uint8_t cmd_len;
void cmd_done(void);

#endif
