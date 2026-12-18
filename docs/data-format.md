# Recording files

Each recording is a pair of files named after the start time:

```
redled_20261215_143012.csv
redled_20261215_143012.json
```

## CSV

| column | |
|---|---|
| `t_s` | seconds since the connection was opened (PC monotonic clock, 0.1 ms resolution) |
| `wall_time` | local date and time, ms resolution |
| `event` | see below |
| `value` | depends on the event |

| event | value | meaning |
|---|---|---|
| `recording` | start / stop | |
| `rise` | cycle number | flicker rising edge; numbers restart at 1 when the stimulus starts |
| `fall` | | flicker falling edge |
| `hz`, `level`, `centre`, `lock`, `running`, `clock`, `hz_display` | new value | a setting changed (from the PC or the front panel); at the start of the recording all current values are written |
| `status` | raw status line | answer to a status request |
| `pulse` | 1 / 0 | centre LED on / off |
| `marker` | text | marker from the user (F2 in the GUI, `mark` in the CLI) |
| `boot`, `reset` | cause | the board restarted: P power, B brown-out, E reset pin, W watchdog, ? unknown |
| `restored` | ok | settings re-applied and confirmed after a reset |
| `restore_failed` | settings | settings could not be confirmed after 3 tries |
| `stall` | stimulus / link | no flicker edge for 2.5 periods; `link` if serial data was garbled at the time |
| `resume` | seconds | edges back after a stall |
| `lost` | count | markers missing (gap in the cycle numbers) |
| `restart` | text | the cycle numbering restarted without a start command (a reset whose message was lost) |
| `garbled` | the line | damaged serial line (never counted as a marker) |
| `reject` | command | the board rejected a command |
| `timer` | | a timed run ended |
| `disconnected` | error | the USB connection was lost |

### Timing

The markers are timestamped by the PC when the serial line arrives. USB
latency adds 1-2 ms on Linux and up to 16 ms with some Windows drivers, with
jitter of the same order. That is fine for event logging, counting cycles
and excluding disturbed epochs. For sample-accurate alignment with an
electrophysiology recording, record the flicker signal (PB2) or the LED
current directly on an input of the acquisition system.

The edge times on the board are exact: half-periods are whole timer ticks
of the calibrated clock.

## JSON

```json
{
  "subject": "M12",
  "note": "40 Hz session, room 2",
  "port": "COM3",
  "baud": 38400,
  "firmware": 6,
  "software": "redled 1.0.0",
  "started": "2026-12-15T14:30:12",
  "stopped": "2026-12-15T15:30:40",
  "settings_at_start": {"hz": 40, "level": 25, "centre": 0, "lock": 1, "running": 1, "clock": 8204331, "hz_display": 1},
  "summary": {"cycles": 144012, "resets": 0, "stalls": 0, "lost": 0, "garbled": 0, "rejects": 0, "board_dropped_lines": 0},
  "rows": 288134,
  "csv": "redled_20261215_143012.csv"
}
```

## Reading a recording (Python)

```python
import pandas as pd

d = pd.read_csv("redled_20261215_143012.csv")
rises = d[d.event == "rise"]
print("cycles:", len(rises))
print("mean frequency: %.4f Hz" % ((len(rises) - 1) / (rises.t_s.iloc[-1] - rises.t_s.iloc[0])))

# epochs to exclude: from each reset or stall to the next resume / restore
bad = d[d.event.isin(["reset", "stall", "resume", "restored"])]
print(bad[["t_s", "event", "value"]])

markers = d[d.event == "marker"][["t_s", "wall_time", "value"]]
```
