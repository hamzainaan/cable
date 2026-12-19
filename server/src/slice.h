#ifndef CABLE_SLICE_H
#define CABLE_SLICE_H

#include <stddef.h>
#include <stdint.h>

struct slice {
    const uint8_t *data;
    size_t len;
};

#endif
