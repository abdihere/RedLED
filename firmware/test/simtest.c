/*
 * simtest.c - runs the real redled firmware (ELF) in the simavr ATmega8
 * simulator and checks its serial protocol, flicker timing, front panel and
 * EEPROM persistence.
 *
 *   make -C firmware test
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdarg.h>
#include <simavr/sim_avr.h>
#include <simavr/sim_elf.h>
#include <simavr/avr_uart.h>
#include <simavr/avr_ioport.h>
#include <simavr/avr_eeprom.h>

#define F_CPU 8000000ULL
#define MS(x) ((uint64_t)(x) * (F_CPU / 1000))

static avr_t *avr;
static avr_irq_t *uart_in;
static int failures, checks;

/* ---------- serial output, one record per line ---------- */
#define MAXLINES 40000
static struct { uint64_t cycle; char text[64]; } lines[MAXLINES];
static int nlines;
static char cur[60];
static int curn;

static void uart_out(struct avr_irq_t *irq, uint32_t value, void *param)
{
    (void)irq; (void)param;
    char c = (char)value;
    if (c == '\n') {
        cur[curn] = 0;
        if (nlines < MAXLINES) {
            lines[nlines].cycle = avr->cycle;
            snprintf(lines[nlines].text, sizeof lines[nlines].text, "%s", cur);
            nlines++;
        }
        curn = 0;
    } else if (curn < (int)sizeof cur - 1) {
        cur[curn++] = c;
    }
}

/* ---------- flicker pin PB2 ---------- */
#define MAXEDGES 20000
static struct { uint64_t cycle; int level; } edges[MAXEDGES];
static int nedges;

static void pb2_change(struct avr_irq_t *irq, uint32_t value, void *param)
{
    (void)irq; (void)param;
    value &= 1;                      /* bit 8 flags a timer-driven output */
    if (nedges && edges[nedges - 1].level == (int)value) return;
    if (nedges < MAXEDGES) { edges[nedges].cycle = avr->cycle; edges[nedges].level = value; nedges++; }
}

/* ---------- helpers ---------- */
static void check(int ok, const char *fmt, ...)
{
    va_list ap;
    checks++;
    if (!ok) failures++;
    printf("  [%s] ", ok ? "ok" : "FAIL");
    va_start(ap, fmt);
    vprintf(fmt, ap);
    va_end(ap);
    printf("\n");
}

static void run(uint64_t cycles)
{
    uint64_t end = avr->cycle + cycles;
    while (avr->cycle < end) {
        int st = avr_run(avr);
        if (st == cpu_Done || st == cpu_Crashed) {
            printf("simulator stopped (state %d) at cycle %llu\n", st, (unsigned long long)avr->cycle);
            exit(2);
        }
    }
}

static void send(const char *s)
{
    for (; *s; s++) {
        avr_raise_irq(uart_in, (uint8_t)*s);
        run(2200);          /* one character time at 38400 baud */
    }
    run(MS(2));
}

/* Inputs driven by the "outside world". simavr re-applies the internal
 * pull-ups whenever the firmware writes PORTD, unless the pins are declared
 * as externally driven. */
static avr_ioport_external_t ext_d = {.name = 'D', .mask = 0, .value = 0};

static void pin(char port, int bit, int level)
{
    if (port == 'D') {
        ext_d.mask |= 1 << bit;
        if (level) ext_d.value |= 1 << bit; else ext_d.value &= ~(1 << bit);
        avr_ioctl(avr, AVR_IOCTL_IOPORT_SET_EXTERNAL('D'), &ext_d);
    }
    avr_raise_irq(avr_io_getirq(avr, AVR_IOCTL_IOPORT_GETIRQ(port), bit), level);
}

static void dump(int from, int to)
{
    for (int i = from; i < to && i < nlines; i++)
        if ((lines[i].text[0] != 'U' && lines[i].text[0] != 'D') || strlen(lines[i].text) > 6)
            printf("      | %s\n", lines[i].text);
}

static int find_line(int from, const char *prefix)
{
    for (int i = from; i < nlines; i++)
        if (strncmp(lines[i].text, prefix, strlen(prefix)) == 0) return i;
    return -1;
}

static int count_lines(int from, const char *prefix)
{
    int n = 0;
    for (int i = from; i < nlines; i++)
        if (strncmp(lines[i].text, prefix, strlen(prefix)) == 0) n++;
    return n;
}

static uint8_t io(uint8_t io_addr) { return avr->data[io_addr + 0x20]; }
#define R_PORTB 0x18
#define R_OCR2  0x23

/* read the 3-digit display by sampling the multiplexed ports */
static void read_display(char out[4])
{
    static const struct { uint8_t seg; char ch; } font[] = {
        {0x3F, '0'}, {0x06, '1'}, {0x5B, '2'}, {0x4F, '3'}, {0x66, '4'}, {0x6D, '5'},
        {0x7D, '6'}, {0x07, '7'}, {0x7F, '8'}, {0x6F, '9'}, {0x00, ' '}, {0x40, '-'},
        {0x71, 'F'}, {0x38, 'L'}, {0x39, 'C'}, {0x3E, 'U'}, {0x54, 'n'},
    };
    strcpy(out, "???");
    for (int k = 0; k < 40; k++) {
        run(F_CPU / 10000);     /* every 0.1 ms */
        uint8_t pb = io(R_PORTB), pc = io(0x15), pd = io(0x12);
        int d = !(pb & 0x40) ? 0 : !(pb & 0x80) ? 1 : !(pd & 0x20) ? 2 : -1;
        if (d < 0) continue;
        uint8_t s = 0;
        if (!(pc & 0x10)) s |= 0x01;  /* a */
        if (!(pc & 0x20)) s |= 0x02;  /* b */
        if (!(pc & 0x02)) s |= 0x04;  /* c */
        if (!(pc & 0x01)) s |= 0x08;  /* d */
        if (!(pb & 0x02)) s |= 0x10;  /* e */
        if (!(pc & 0x08)) s |= 0x20;  /* f */
        if (!(pc & 0x04)) s |= 0x40;  /* g */
        char ch = '?';
        for (unsigned i = 0; i < sizeof font / sizeof font[0]; i++) if (font[i].seg == s) ch = font[i].ch;
        out[d] = ch;
    }
    for (int k = 0; k < 3; k++) if (out[k] == '0' && (k < 2 && out[k + 1] != ' ' && (out[k + 1] < '0' || out[k + 1] > '9'))) out[k] = 'O';
    if (out[1] == '0' && out[0] == 'L') out[1] = 'O';          /* 0 and O are the same glyph */
}

/* half-periods (cycles) of PB2 between edge index a and b */
static int all_intervals(int a, int b, uint64_t expect_a, uint64_t expect_b, int *n_a, int *n_b)
{
    int ok = 1;
    *n_a = *n_b = 0;
    for (int i = a + 1; i < b; i++) {
        uint64_t d = edges[i].cycle - edges[i - 1].cycle;
        if (d >= expect_a - 16 && d <= expect_a + 16) (*n_a)++;
        else if (d >= expect_b - 16 && d <= expect_b + 16) (*n_b)++;
        else { ok = 0; printf("      odd half-period %llu cycles at edge %d\n", (unsigned long long)d, i); }
    }
    return ok;
}

static void quadrature_step(int cw)
{
    /* one detent: A and B go through a full quadrature cycle */
    static const int seq_cw[4][2]  = {{1,0},{1,1},{0,1},{0,0}};
    static const int seq_ccw[4][2] = {{0,1},{1,1},{1,0},{0,0}};
    for (int i = 0; i < 4; i++) {
        const int *s = cw ? seq_cw[i] : seq_ccw[i];
        pin('D', 3, s[1]);
        pin('D', 2, s[0]);
        run(MS(2));
    }
}

int main(int argc, char **argv)
{
    if (argc < 2) { fprintf(stderr, "usage: simtest redled.elf\n"); return 1; }
    elf_firmware_t fw;
    memset(&fw, 0, sizeof fw);
    if (elf_read_firmware(argv[1], &fw)) { fprintf(stderr, "cannot read %s\n", argv[1]); return 1; }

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
    uart_in = avr_io_getirq(avr, AVR_IOCTL_UART_GETIRQ('0'), UART_IRQ_INPUT);
    avr_irq_register_notify(avr_io_getirq(avr, AVR_IOCTL_IOPORT_GETIRQ('B'), 2), pb2_change, NULL);

    /* EEPROM as the flash script leaves it: 8 MHz calibration byte + inverse */
    {
        uint8_t cal[2] = {0x9D, 0x62};
        avr_eeprom_desc_t d = {.ee = cal, .offset = 0, .size = 2};
        avr_ioctl(avr, AVR_IOCTL_EEPROM_SET, &d);
    }

    /* buttons released, encoder idle (pull-ups) */
    pin('D', 7, 1); pin('D', 6, 1); pin('D', 2, 0); pin('D', 3, 0);

    int mark, e0, e1, na = 0, nb = 0, i, ok;
    char disp[4];

    printf("boot\n");
    run(MS(50));
    check(find_line(0, "R,") >= 0, "boot message R,<cause> (%s)", find_line(0, "R,") >= 0 ? lines[find_line(0, "R,")].text : "-");
    check(find_line(0, "V6") >= 0, "version V6");
    i = find_line(0, "Q,");
    check(i >= 0 && strncmp(lines[i].text, "Q,V6,H40,L25,M1,C0,K0,S1,N", 26) == 0, "status after boot: %s", i >= 0 ? lines[i].text : "-");
    read_display(disp);
    check(strcmp(disp, " 40") == 0, "display shows ' 40' (got '%s')", disp);
    check(io(R_OCR2) == 125, "brightness PWM OCR2 = 125 for level 25 (got %d)", io(R_OCR2));
    check(io(0x31) == 0x9D, "OSCCAL loaded from the EEPROM calibration (0x%02X)", io(0x31));

    printf("flicker at 40 Hz\n");
    mark = nlines; e0 = nedges;
    run(MS(500));
    e1 = nedges;
    ok = all_intervals(e0, e1, 100000, 100000, &na, &nb);
    check(ok && na > 30, "every half-period is 100000 cycles = 12.5 ms (%d checked)", na);
    {
        int ups = 0, downs = 0, bad = 0, expect = -1;
        for (i = mark; i < nlines; i++) {
            const char *t = lines[i].text;
            if (t[0] != 'U' && strcmp(t, "D") != 0) continue;
            int lv = -1;
            for (int k = nedges - 1; k >= 0; k--) if (edges[k].cycle <= lines[i].cycle) { lv = edges[k].level; break; }
            if (t[0] == 'U') {
                ups++;
                if (lv != 1) bad++;
                int n = atoi(t + 1);
                if (expect >= 0 && n != expect) bad++;
                expect = n + 1;
            } else {
                downs++;
                if (lv != 0) bad++;
            }
        }
        check(ups >= 19 && downs >= 19 && bad == 0, "U<n>/D markers match the pin level and count up without gaps (%d U, %d D, %d bad)", ups, downs, bad);
    }

    printf("frequency change\n");
    e0 = nedges; mark = nlines;
    send("H60\n");
    run(MS(400));
    check(find_line(mark, "H60") >= 0, "H60 acknowledged");
    ok = all_intervals(e0, nedges, 100000, 66664, &na, &nb);
    check(ok && nb > 30, "glitch-free switch: half-periods only 12.5 ms or 8.333 ms (%d + %d)", na, nb);

    printf("clock trim\n");
    mark = nlines;
    send("T8200000\n");
    run(MS(50));
    e0 = nedges;
    run(MS(300));
    check(find_line(mark, "T8200000") >= 0, "T8200000 acknowledged");
    ok = all_intervals(e0, nedges, 68336, 68336, &na, &nb);
    check(ok && na > 30, "with an 8.2 MHz clock the half-period is 8542 ticks (exactly 60.00 Hz on that chip), %d checked", na);
    send("T8000000\n");

    printf("brightness\n");
    send("L10\n");
    check(io(R_OCR2) == 50, "L10 -> OCR2 = 50 (got %d)", io(R_OCR2));

    printf("stop / start\n");
    mark = nlines;
    send("S0\n");
    run(MS(10));
    e0 = nedges; int m2 = nlines;
    run(MS(300));
    check(find_line(mark, "S0") >= 0, "S0 acknowledged");
    check(nedges == e0 && !(io(R_PORTB) & 0x04), "flicker pin held low, no edges while stopped");
    check(io(R_PORTB) & 0x08, "brightness pin held high (LEDs off) while stopped");
    check(count_lines(m2, "U") == 0 && count_lines(m2, "D") == 0, "no markers while stopped");
    read_display(disp);
    check(strcmp(disp, "OFF") == 0, "display shows OFF (got '%s')", disp);
    mark = nlines; e0 = nedges;
    send("S1\n");
    run(MS(40));
    i = find_line(mark, "U");
    check(i >= 0 && strcmp(lines[i].text, "U1") == 0, "restart counts from U1 (%s)", i >= 0 ? lines[i].text : "-");
    check(nedges > e0 && edges[e0].level == 1, "first edge after start is rising");

    printf("bad commands\n");
    mark = nlines;
    send("H0\n"); send("H101\n"); send("L51\n"); send("C2\n"); send("Q\n"); send("T100\n"); send("?x\n"); send("S\n");
    check(count_lines(mark, "X,") == 8, "8 bad commands rejected with X,<cmd> (%d)", count_lines(mark, "X,"));
    send("?\n");
    run(MS(30));
    if (getenv("DUMP")) dump(mark, nlines);
    i = find_line(mark, "Q,");
    check(i >= 0 && strncmp(lines[i].text, "Q,V6,H60,L10,M1,C0,K0,S1,N", 26) == 0, "status still H60 L10: %s", i >= 0 ? lines[i].text : "-");

    printf("front panel\n");
    mark = nlines;
    quadrature_step(1);
    run(MS(20));
    if (getenv("DUMP")) dump(mark, nlines);
    check(find_line(mark, "H61") >= 0 && find_line(mark, "H62") >= 0, "knob clockwise: 60 -> 62 Hz");
    quadrature_step(0);
    check(find_line(mark, "H60") >= 0, "knob counter-clockwise: back to 60 Hz");
    mark = nlines;
    pin('D', 7, 0); run(MS(100)); pin('D', 7, 1); run(MS(50));
    check(find_line(mark, "M0") >= 0, "MODE short press -> brightness display (M0)");
    read_display(disp);
    check(strcmp(disp, " 20") == 0, "display shows brightness 20 %% for level 10 (got '%s')", disp);
    mark = nlines;
    pin('D', 7, 0); run(MS(100)); pin('D', 7, 1); run(MS(50));
    if (getenv("DUMP")) { printf("   second short press:\n"); dump(mark, nlines); }
    mark = nlines;
    pin('D', 7, 0); run(MS(1700));
    check(find_line(mark, "S0") >= 0, "MODE held 1.5 s -> stimulus stopped (S0)");
    pin('D', 7, 1); run(MS(50));
    check(find_line(mark, "M") < 0, "releasing after a long press does not switch the display");
    mark = nlines;
    pin('D', 7, 0); run(MS(1700)); pin('D', 7, 1); run(MS(50));
    check(find_line(mark, "S1") >= 0, "MODE held again -> running (S1)");

    printf("panel lock\n");
    mark = nlines;
    send("K1\n");
    run(MS(20));
    quadrature_step(1);
    pin('D', 6, 0); run(MS(100)); pin('D', 6, 1); run(MS(50));
    read_display(disp);
    check(find_line(mark, "H6") < 0 && find_line(mark, "C1") < 0, "locked: knob and CENTRE ignored");
    check(strcmp(disp, "LOC") == 0, "locked panel shows LOC when touched (got '%s')", disp);
    mark = nlines;
    pin('D', 7, 0); pin('D', 6, 0); run(MS(3200)); pin('D', 7, 1); pin('D', 6, 1); run(MS(50));
    check(find_line(mark, "K0") >= 0, "MODE + CENTRE held 3 s unlocks the panel (K0)");
    check(find_line(mark, "S") < 0, "the unlock combination does not stop the stimulus");
    check(find_line(mark, "M") < 0 && find_line(mark, "C") < 0, "...and does not switch the display or the centre LED");

    printf("centre LED sequence\n");
    mark = nlines;
    send("C1\n");
    run(MS(10500));
    i = find_line(mark, "P1");
    int j = find_line(mark, "P0");
    check(i >= 0, "C1 -> centre pulse P1 within 10 s");
    if (i >= 0) {
        double t_on = (lines[i].cycle - lines[find_line(mark, "C1")].cycle) / (double)F_CPU;
        check(t_on >= 4.99 && t_on <= 9.05, "first pulse after %.2f s (5-9 s)", t_on);
    }
    if (i >= 0 && j >= 0) {
        double w = (lines[j].cycle - lines[i].cycle) / (double)F_CPU * 1000;
        check(w > 245 && w < 256, "pulse lasts %.1f ms (250)", w);
    }
    send("C0\n");

    printf("persistence across a reset\n");
    send("K1\n"); send("H45\n"); send("T8100000\n");
    run(MS(2600));                      /* Hz is saved 2 s after the last change */
    mark = nlines;
    curn = 0;
    {
        /* leftovers of older firmware at addresses 0-1 must not be taken as calibration */
        uint8_t old[2] = {0xA5, 40};
        avr_eeprom_desc_t d = {.ee = old, .offset = 0, .size = 2};
        avr_ioctl(avr, AVR_IOCTL_EEPROM_SET, &d);
    }
    avr_reset(avr);
    pin('D', 7, 1); pin('D', 6, 1);
    run(MS(50));
    i = find_line(mark, "Q,");
    check(i >= 0 && strncmp(lines[i].text, "Q,V6,H45,L10,M1,C0,K1,S1,N", 26) == 0 && strstr(lines[i].text, "T8100000"),
          "after reset: %s", i >= 0 ? lines[i].text : "-");
    check(io(0x31) != 0xA5, "old EEPROM data is not loaded into OSCCAL (0x%02X)", io(0x31));
    e0 = nedges;
    run(MS(300));
    ok = all_intervals(e0, nedges, 90000, 90000, &na, &nb);
    check(ok && na > 20, "stimulus resumes at 45 Hz with the stored 8.1 MHz clock (%d half-periods of 90000 cycles)", na);

    printf("factory defaults\n");
    mark = nlines;
    send("Z\n");
    run(MS(60));
    if (getenv("DUMP")) dump(mark, nlines);
    i = find_line(mark, "Q,");
    check(i >= 0 && strncmp(lines[i].text, "Q,V6,H40,L25,M1,C0,K0,S1,N", 26) == 0 && strstr(lines[i].text, "T8100000"),
          "Z restores defaults, keeps the clock: %s", i >= 0 ? lines[i].text : "-");

    printf("serial load\n");
    mark = nlines;
    send("H100\n");
    for (int k = 0; k < 10; k++) { send("?\n"); run(MS(10)); }
    run(MS(500));
    i = find_line(mark + 1, "Q,");
    int last = -1;
    for (int k = mark; k < nlines; k++) if (lines[k].text[0] == 'Q') last = k;
    check(last >= 0 && strstr(lines[last].text, ",O0"), "100 Hz markers + a status request every 12 ms: nothing dropped (%s)", last >= 0 ? lines[last].text : "-");

    printf("\n%d checks, %d failed\n", checks, failures);
    return failures ? 1 : 0;
}
