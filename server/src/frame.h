#ifndef CABLE_FRAME_H
#define CABLE_FRAME_H

#include "buffer.h"
#include "slice.h"

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

enum {
    PROTOCOL_VERSION = 1,
    NAME_MAX_LEN = 32,
    PAYLOAD_MAX_LEN = 65536,
    PING_MAX_LEN = 64,
    FRAME_HEADER_LEN = 4,
    FRAME_MAX_LEN = 2 + NAME_MAX_LEN + PAYLOAD_MAX_LEN,
};

enum frame_type {
    FRAME_HELLO = 0x01,
    FRAME_SEND = 0x02,
    FRAME_PING = 0x03,
    FRAME_READY = 0x81,
    FRAME_DELIVER = 0x82,
    FRAME_PONG = 0x83,
    FRAME_ERROR = 0x84,
};

enum relay_error {
    ERROR_BAD_FRAME = 1,
    ERROR_BAD_VERSION = 2,
    ERROR_BAD_NAME = 3,
    ERROR_NAME_TAKEN = 4,
    ERROR_NOT_FOUND = 5,
    ERROR_BUSY = 6,
};

enum parse_status {
    PARSE_MORE,
    PARSE_DONE,
    PARSE_BAD,
};

struct frame {
    uint8_t type;
    struct slice body;
};

enum parse_status frame_parse(struct slice input, struct frame *frame, size_t *used);
bool frame_address(const struct frame *frame, struct slice *name, struct slice *payload);
size_t frame_length(const struct slice *parts, size_t count);
bool frame_write(struct buffer *out, uint8_t type, const struct slice *parts, size_t count);
bool name_valid(struct slice name);

#endif
