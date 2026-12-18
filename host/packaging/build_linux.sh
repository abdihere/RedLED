#!/bin/sh
# Builds dist/RedLED (GUI) and dist/redled-cli as single-file Linux binaries.
# The binaries run on distributions with the same or a newer glibc than the
# build machine, so build on the oldest system you need to support.
# (NixOS: run from source with nix-shell instead; see docs/install.md.)
#
#   cd host && python3 -m venv .venv-build && . .venv-build/bin/activate
#   sh packaging/build_linux.sh
set -e
cd "$(dirname "$0")/.."

python -c "import tkinter" || { echo "Python needs tkinter (apt install python3-tk)"; exit 1; }
python -m pip install -r packaging/requirements-build.txt
python -m pip install .

pyinstaller --noconfirm --clean --onefile --windowed --name RedLED packaging/redled_gui.py
pyinstaller --noconfirm --clean --onefile --console --name redled-cli packaging/redled_cli.py

echo
echo "built: dist/RedLED and dist/redled-cli"
