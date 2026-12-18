# Serial protocol (firmware 6)

38400 baud, 8 data bits, no parity, 1 stop bit. ASCII text lines ending in
`\n` (`\r` is accepted from the PC). Commands are at most 15 characters.

## PC to board

| command | range | effect | reply |
|---|---|---|---|
| `?` | | status | `Q,...` |
| `H<n>` | 1-100 | flicker frequency, Hz; applied at the next edge | `H<n>` |
| `L<n>` | 1-50 | brightness level (display shows 2n %) | `L<n>` |
| `C0` / `C1` | | centre-LED sequence off / on | `C<n>` |
| `K0` / `K1` | | front panel unlocked / locked | `K<n>` |
| `M0` / `M1` | | display shows brightness / Hz | `M<n>` |
| `S0` / `S1` | | stimulus stop / start (start restarts the cycle count) | `S<n>` |
| `T<n>` | 7000000-9000000 | the chip's measured clock, Hz | `T<n>` |
| `Z` | | defaults: H40 L25 C0 K0 M1 S1 (the clock is kept) | replies + `Q,...` |

Anything else, or a value out of range, is answered with `X,<first char>`.
A line received with a framing error is dropped without a reply. Sending
`\n` before a command ends any half line of noise.

Every reply echoes the value now in force, so the PC can confirm each
command. Settings changed on the front panel are reported the same way.

## Board to PC

| line | meaning |
|---|---|
| `R,<c>` | the board started. c: `P` power-on, `B` brown-out, `E` reset pin, `W` watchdog, `?` none of these |
| `V6` | firmware version, after `R` |
| `Q,V6,H40,L25,M1,C0,K0,S1,N123,T8000000,O0` | status: version, Hz, level, display mode, centre sequence, lock, running, cycle count, stored clock, lines dropped because the transmit buffer was full |
| `H<n>` `L<n>` `M<n>` `C<n>` `K<n>` `S<n>` `T<n>` | a setting changed |
| `U<n>` | flicker rising edge, cycle n (1, 2, 3, ... 65535, 0, 1, ...) |
| `D` | flicker falling edge |
| `P1` / `P0` | centre LED on / off |
| `X,<c>` | command c rejected |

After a restart the board sends `R,<c>`, `V6` and a status line, and resumes
with the settings saved in EEPROM.

Lines are queued whole: when the 256-byte transmit buffer is full a complete
line is dropped (and counted in `O`), never part of one. `U` markers are sent
from the timer interrupt within a few microseconds of the edge.

## Timing

The flicker is Timer1 in CTC mode with a divider of 8 (64 below 8 Hz):

```
half-period ticks N = round(clock / (2 x divider x Hz))
output frequency    = real clock / (2 x divider x N)
```

`clock` is the value set with `T`, so when it equals the chip's real clock
the output is exact to within one tick (0.008 % at 100 Hz, less below).

## Example session

```
> ?
< Q,V6,H40,L25,M1,C0,K0,S1,N8812,T8204331,O0
> H60
< H60
< U8813
< D
> S0
< S0
> S1
< S1
< U1
< D
< U2
```
