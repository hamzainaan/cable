#include "buffer.h"

#include <stdlib.h>
#include <string.h>

enum { BUFFER_MIN = 4096 };

size_t buffer_size(const struct buffer *buf)
{
    return buf->tail - buf->head;
}

const uint8_t *buffer_begin(const struct buffer *buf)
{
    return buf->data ? buf->data + buf->head : NULL;
}

uint8_t *buffer_reserve(struct buffer *buf, size_t len)
{
    size_t size = buffer_size(buf);
    if (buf->head > 0 && buf->cap - buf->tail < len) {
        memmove(buf->data, buf->data + buf->head, size);
        buf->head = 0;
        buf->tail = size;
    }
    if (buf->cap - buf->tail >= len && buf->data)
        return buf->data + buf->tail;

    size_t cap = buf->cap ? buf->cap : BUFFER_MIN;
    while (cap - size < len) {
        if (cap > SIZE_MAX / 2)
            return NULL;
        cap *= 2;
    }
    uint8_t *data = realloc(buf->data, cap);
    if (!data)
        return NULL;
    buf->data = data;
    buf->cap = cap;
    return data + buf->tail;
}

void buffer_commit(struct buffer *buf, size_t len)
{
    buf->tail += len;
}

bool buffer_append(struct buffer *buf, const void *data, size_t len)
{
    if (len == 0)
        return true;
    uint8_t *dst = buffer_reserve(buf, len);
    if (!dst)
        return false;
    memcpy(dst, data, len);
    buffer_commit(buf, len);
    return true;
}

void buffer_consume(struct buffer *buf, size_t len)
{
    buf->head += len;
    if (buf->head == buf->tail)
        buffer_release(buf);
}

void buffer_release(struct buffer *buf)
{
    free(buf->data);
    *buf = (struct buffer){0};
}
