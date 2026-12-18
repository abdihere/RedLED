#!/bin/sh
# Flash the redled firmware and store the chip's factory 8 MHz oscillator
# calibration in EEPROM addresses 0 and 1 (value, inverted value), where the
# firmware loads it at boot.
#
#   sh flash.sh                                   USBasp, prebuilt hex
#   sh flash.sh -c usbasp -- ../build/redled.hex
#   sh flash.sh -c stk500v1 -P /dev/ttyACM0 -b 19200      (Arduino as ISP)
#
# Everything before "--" is passed to avrdude; "-p m8" is added for you.
set -e
AVRDUDE=${AVRDUDE:-avrdude}
here=$(cd "$(dirname "$0")" && pwd)

args=""
while [ $# -gt 0 ] && [ "$1" != "--" ]; do args="$args $1"; shift; done
[ "$1" = "--" ] && shift
hex=${1:-$here/../prebuilt/redled.hex}
[ -n "$args" ] || args="-c usbasp"
case " $args " in *" -p "*) ;; *) args="$args -p m8" ;; esac

[ -f "$hex" ] || { echo "no firmware file: $hex"; exit 1; }
command -v "$AVRDUDE" >/dev/null || { echo "avrdude not found (apt install avrdude)"; exit 1; }

tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT

echo "== reading the factory oscillator calibration"
# shellcheck disable=SC2086
"$AVRDUDE" $args -U calibration:r:"$tmp":h
# four bytes: 1, 2, 4 and 8 MHz; the firmware runs at 8 MHz
cal=$(tr -d ' \r\n' < "$tmp" | cut -d, -f4)
case "$cal" in
    0x*) echo "   8 MHz calibration byte: $cal" ;;
    *) echo "could not read the calibration bytes (got '$(cat "$tmp")')"; exit 1 ;;
esac
inv=$(printf '0x%02x' $(( 0xFF ^ cal )))

echo "== flashing $hex and storing the calibration"
# shellcheck disable=SC2086
"$AVRDUDE" $args -U flash:w:"$hex":i -U eeprom:w:"$cal,$inv":m

echo
echo "done. Connect the board over USB and start RedLED Control."
