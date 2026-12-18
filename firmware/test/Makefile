# builds the simavr test harness
#   Debian/Ubuntu: apt install simavr libsimavr-dev libelf-dev
#   NixOS:         nix-shell (repository root)
SIMAVR_CFLAGS ?= $(shell pkg-config --cflags simavr 2>/dev/null || echo -I/usr/include/simavr)
SIMAVR_LIBS   ?= $(shell pkg-config --libs simavr 2>/dev/null || echo -lsimavr) -lelf
CFLAGS = -O2 -Wall -Wextra $(SIMAVR_CFLAGS)

all: build/simtest build/simbridge

build/simtest: simtest.c | build
	$(CC) $(CFLAGS) -o $@ $< $(SIMAVR_LIBS)

build/simbridge: simbridge.c | build
	$(CC) $(CFLAGS) -o $@ $< $(SIMAVR_LIBS)

build:
	mkdir -p $@

.PHONY: all clean
clean:
	rm -rf build
