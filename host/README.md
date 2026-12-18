# redled (PC software)

GUI and command-line tool for the redled flicker LED stimulator with firmware 6.
See the repository README and docs/install.md.

```
python3 -m venv .venv
. .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install .               # Python 3.8 or newer
redled-gui                  # the GUI
redled-cli --list           # serial ports
redled-cli COM3 --start --minutes 30 --log data
redled-cli SIM --start      # simulated board, no hardware needed
```
