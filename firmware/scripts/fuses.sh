#!/bin/sh
# Set the fuses once per chip (needs the same programmer options as flash.sh).
#
#   lfuse 0x24  internal RC 8 MHz, slow start-up, brown-out reset at 4.0 V
#   hfuse 0xD1  ISP enabled, EEPROM kept on chip erase (settings and clock
#               calibration survive firmware updates)
#
# For a weak 5 V supply use LFUSE=0xA4 (brown-out at 2.7 V instead).
#
#   sh fuses.sh -c usbasp
set -e
AVRDUDE=${AVRDUDE:-avrdude}
LFUSE=${LFUSE:-0x24}
HFUSE=${HFUSE:-0xD1}
args="$*"
[ -n "$args" ] || args="-c usbasp"
case " $args " in *" -p "*) ;; *) args="$args -p m8" ;; esac
# shellcheck disable=SC2086
"$AVRDUDE" $args -U lfuse:w:"$LFUSE":m -U hfuse:w:"$HFUSE":m
