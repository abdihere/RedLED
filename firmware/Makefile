# redled firmware - ATmega8A, internal 8 MHz RC oscillator
#
#   make                 build build/redled.hex
#   make flash           build, read the oscillator calibration, flash
#   make fuses           once per chip: lfuse 0x24 (8 MHz internal RC, brown-out
#                        reset at 4.0 V), hfuse 0xD1 (EEPROM kept on chip erase)
#   make prebuilt        copy the build to prebuilt/redled.hex
#   make size            show flash / RAM use
#   make test            run the firmware in the simavr simulator (needs simavr)
#
#   Programmer options:  make flash PROGRAMMER=usbasp
#                        make flash PROGRAMMER=stk500v1 PORT=/dev/ttyACM0 BAUD=19200   (Arduino as ISP)

MCU        = atmega8
F_CPU      = 8000000UL
PROGRAMMER ?= usbasp
PORT       ?=
BAUD       ?=
AVRDUDE    ?= avrdude

CC      = avr-gcc
OBJCOPY = avr-objcopy
SIZE    = avr-size

SRC     = $(wildcard src/*.c)
BUILD   = build
CFLAGS  = -mmcu=$(MCU) -DF_CPU=$(F_CPU) -Os -std=gnu11 -Wall -Wextra -Werror \
          -ffunction-sections -fdata-sections -flto
LDFLAGS = -mmcu=$(MCU) -Wl,--gc-sections -flto -Os

AVRDUDE_ARGS = -c $(PROGRAMMER) -p m8 $(if $(PORT),-P $(PORT)) $(if $(BAUD),-b $(BAUD))

.PHONY: all flash fuses size test prebuilt clean

all: $(BUILD)/redled.hex

$(BUILD)/redled.elf: $(SRC) $(wildcard src/*.h) | $(BUILD)
	$(CC) $(CFLAGS) $(LDFLAGS) -o $@ $(SRC)

$(BUILD)/redled.hex: $(BUILD)/redled.elf
	$(OBJCOPY) -O ihex -R .eeprom -R .noinit $< $@
	@$(SIZE) $<

$(BUILD):
	mkdir -p $@

size: $(BUILD)/redled.elf
	$(SIZE) --format=avr --mcu=$(MCU) $<

flash: $(BUILD)/redled.hex
	sh scripts/flash.sh $(AVRDUDE_ARGS) -- $<

fuses:
	$(AVRDUDE) $(AVRDUDE_ARGS) -U lfuse:w:0x24:m -U hfuse:w:0xD1:m

prebuilt: $(BUILD)/redled.hex
	cp $< prebuilt/redled.hex

test: $(BUILD)/redled.elf
	$(MAKE) -C test
	./test/build/simtest $(BUILD)/redled.elf

clean:
	rm -rf $(BUILD) test/build
