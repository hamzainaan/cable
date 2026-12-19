#include "frame.h"

#include <string.h>

static uint32_t read_u32(const uint8_t *src)
{
    return (uint32_t)src[0] << 24 | (uint32_t)src[1] << 16 | (uint32_t)src[2] << 8 | src[3];
}

static void write_u32(uint8_t *dst, uint32_t value)
{
    dst[0] = (uint8_t)(value >> 24);
    dst[1] = (uint8_t)(value >> 16);
    dst[2] = (uint8_t)(value >> 8);
    dst[3] = (uint8_t)value;
}

static bool name_char(uint8_t c)
{
    return (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '.' || c == '_' || c == '-';
}

enum parse_status frame_parse(struct slice input, struct frame *frame, size_t *used)
{
    if (input.len < FRAME_HEADER_LEN)
        return PARSE_MORE;
    uint32_t len = read_u32(input.data);
    if (len < 1 || len > FRAME_MAX_LEN)
        return PARSE_BAD;
    if (input.len - FRAME_HEADER_LEN < len)
        return PARSE_MORE;

    frame->type = input.data[FRAME_HEADER_LEN];
    frame->body = (struct slice){input.data + FRAME_HEADER_LEN + 1, len - 1};
    *used = FRAME_HEADER_LEN + len;
    return PARSE_DONE;
}

bool frame_address(const struct frame *frame, struct slice *name, struct slice *payload)
{
    struct slice body = frame->body;
    if (body.len < 1 || body.len - 1 < body.data[0])
        return false;

    *name = (struct slice){body.data + 1, body.data[0]};
    *payload = (struct slice){body.data + 1 + name->len, body.len - 1 - name->len};
    return name_valid(*name) && payload->len <= PAYLOAD_MAX_LEN;
}

size_t frame_length(const struct slice *parts, size_t count)
{
    size_t len = FRAME_HEADER_LEN + 1;
    for (size_t i = 0; i < count; i++)
        len += parts[i].len;
    return len;
}

bool frame_write(struct buffer *out, uint8_t type, const struct slice *parts, size_t count)
{
    size_t len = frame_length(parts, count);
    if (len - FRAME_HEADER_LEN > FRAME_MAX_LEN)
        return false;
    uint8_t *dst = buffer_reserve(out, len);
    if (!dst)
        return false;

    write_u32(dst, (uint32_t)(len - FRAME_HEADER_LEN));
    dst[FRAME_HEADER_LEN] = type;
    size_t at = FRAME_HEADER_LEN + 1;
    for (size_t i = 0; i < count; i++) {
        if (parts[i].len)
            memcpy(dst + at, parts[i].data, parts[i].len);
        at += parts[i].len;
    }
    buffer_commit(out, len);
    return true;
}

bool name_valid(struct slice name)
{
    if (name.len < 1 || name.len > NAME_MAX_LEN)
        return false;
    for (size_t i = 0; i < name.len; i++)
        if (!name_char(name.data[i]))
            return false;
    return true;
}
