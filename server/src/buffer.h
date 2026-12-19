#ifndef CABLE_BUFFER_H
#define CABLE_BUFFER_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

struct buffer {
    uint8_t *data;
    size_t head;
    size_t tail;
    size_t cap;
};

size_t buffer_size(const struct buffer *buf);
const uint8_t *buffer_begin(const struct buffer *buf);
uint8_t *buffer_reserve(struct buffer *buf, size_t len);
void buffer_commit(struct buffer *buf, size_t len);
bool buffer_append(struct buffer *buf, const void *data, size_t len);
void buffer_consume(struct buffer *buf, size_t len);
void buffer_release(struct buffer *buf);

#endif
