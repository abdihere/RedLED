/*
 * simbridge.c - run the redled firmware in the simavr ATmega8 model, in real
 * time, and expose its serial port as a pseudo-terminal. The PC software can
 * then talk to the real firmware without hardware:
 *
 *   ./test/build/simbridge build/redled.elf        prints e.g. /dev/pts/5
 *   redled-cli /dev/pts/5
 *
 * Signals: SIGUSR1 resets the chip (as the reset pin would), SIGTERM quits.
 */
#define _XOPEN_SOURCE 700
#define _DEFAULT_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <termios.h>
#include <time.h>
#include <unistd.h>
#include <simavr/sim_avr.h>
#include <simavr/sim_elf.h>
#include <simavr/avr_uart.h>
#include <simavr/avr_ioport.h>

#define F_CPU 8000000ULL
#define CHAR_CYCLES 2084            /* one character at 38400 baud */

static avr_t *avr;
static int master = -1;
static volatile sig_atomic_t want_reset, want_quit;

static void on_signal(int sig)
{
    if (sig == SIGUSR1) want_reset = 1; else want_quit = 1;
}

static void uart_out(struct avr_irq_t *irq, uint32_t value, void *param)
{
    (void)irq; (void)param;
    uint8_t c = (uint8_t)value;
    if (write(master, &c, 1) < 0 && errno != EAGAIN) { /* nobody listening: drop */ }
}

static uint64_t now_ns(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000000ULL + ts.tv_nsec;
}

int main(int argc, char **argv)
{
    if (argc < 2) { fprintf(stderr, "usage: simbridge redled.elf\n"); return 1; }
    elf_firmware_t fw;
    memset(&fw, 0, sizeof fw);
    if (elf_read_firmware(argv[1], &fw)) { fprintf(stderr, "cannot read %s\n", argv[1]); return 1; }

    master = posix_openpt(O_RDWR | O_NOCTTY);
    if (master < 0 || grantpt(master) || unlockpt(master)) { perror("pty"); return 1; }
    const char *slave_name = ptsname(master);
    int slave = open(slave_name, O_RDWR | O_NOCTTY);     /* keep one end open, raw */
    struct termios t;
    tcgetattr(slave, &t);
    cfmakeraw(&t);
    tcsetattr(slave, TCSANOW, &t);
    fcntl(master, F_SETFL, O_NONBLOCK);

    avr = avr_make_mcu_by_name("atmega8");
    avr_init(avr);
    avr_load_firmware(avr, &fw);
    avr->frequency = F_CPU;
    avr->log = LOG_ERROR;

    uint32_t flags = 0;
    avr_ioctl(avr, AVR_IOCTL_UART_GET_FLAGS('0'), &flags);
    flags &= ~AVR_UART_FLAG_STDIO;
    avr_ioctl(avr, AVR_IOCTL_UART_SET_FLAGS('0'), &flags);
    avr_irq_register_notify(avr_io_getirq(avr, AVR_IOCTL_UART_GETIRQ('0'), UART_IRQ_OUTPUT), uart_out, NULL);
    avr_irq_t *uart_in = avr_io_getirq(avr, AVR_IOCTL_UART_GETIRQ('0'), UART_IRQ_INPUT);

    /* buttons released, encoder idle */
    avr_ioport_external_t ext = {.name = 'D', .mask = 0xCC, .value = 0xC0};
    avr_ioctl(avr, AVR_IOCTL_IOPORT_SET_EXTERNAL('D'), &ext);

    signal(SIGUSR1, on_signal);
    signal(SIGTERM, on_signal);
    signal(SIGINT, on_signal);

    printf("%s\n", slave_name);
    fflush(stdout);

    uint8_t rx[4096];
    size_t rx_n = 0, rx_i = 0;
    uint64_t next_rx = 0, start_cycle = avr->cycle, t0 = now_ns();

    while (!want_quit) {
        uint64_t end = avr->cycle + F_CPU / 1000;      /* 1 ms of chip time */
        while (avr->cycle < end) {
            if (rx_i < rx_n && avr->cycle >= next_rx) {
                avr_raise_irq(uart_in, rx[rx_i++]);
                next_rx = avr->cycle + CHAR_CYCLES;
            }
            int st = avr_run(avr);
            if (st == cpu_Done || st == cpu_Crashed) { fprintf(stderr, "simulator stopped (%d)\n", st); return 2; }
        }
        if (rx_i == rx_n) {
            rx_i = rx_n = 0;
            ssize_t n = read(master, rx, sizeof rx);
            if (n > 0) rx_n = (size_t)n;
        }
        if (want_reset) {
            want_reset = 0;
            avr_reset(avr);
        }
        /* real time: never run ahead of the wall clock */
        uint64_t chip_ns = (avr->cycle - start_cycle) * 1000ULL / (F_CPU / 1000000ULL);
        uint64_t wall_ns = now_ns() - t0;
        if (chip_ns > wall_ns) {
            struct timespec d = {.tv_sec = 0, .tv_nsec = (long)(chip_ns - wall_ns)};
            nanosleep(&d, NULL);
        }
    }
    close(slave);
    close(master);
    return 0;
}
