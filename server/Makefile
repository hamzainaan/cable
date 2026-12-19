CC ?= cc
CFLAGS ?= -O2 -g
LDFLAGS ?=
PREFIX ?= /usr/local

WARNINGS = -std=c11 -Wall -Wextra -Wpedantic -Wshadow -Wstrict-prototypes -Wmissing-prototypes
HARDENING = -D_GNU_SOURCE -U_FORTIFY_SOURCE -D_FORTIFY_SOURCE=3 -fstack-protector-strong \
	-fstack-clash-protection -fPIE
ALL_CFLAGS = $(WARNINGS) $(HARDENING) $(CFLAGS)
ALL_LDFLAGS = -pie -Wl,-z,relro,-z,now $(LDFLAGS)
LDLIBS = -lssl -lcrypto

HEADERS = $(wildcard src/*.h)
OBJECTS = $(patsubst %.c,%.o,$(wildcard src/*.c))
CORE = src/buffer.o src/frame.o src/registry.o

all: cable-relay

cable-relay: $(OBJECTS)
	$(CC) $(ALL_CFLAGS) $(ALL_LDFLAGS) -o $@ $^ $(LDLIBS)

src/%.o: src/%.c $(HEADERS)
	$(CC) $(ALL_CFLAGS) -c -o $@ $<

tests/unit: tests/unit.c $(CORE)
	$(CC) $(ALL_CFLAGS) $(ALL_LDFLAGS) -o $@ $^

test: tests/unit
	./tests/unit

install: cable-relay
	install -D -m 0755 cable-relay $(DESTDIR)$(PREFIX)/bin/cable-relay

format:
	clang-format -i src/*.c src/*.h tests/*.c

clean:
	rm -f cable-relay tests/unit src/*.o

.PHONY: all test install format clean
