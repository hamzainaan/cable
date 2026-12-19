#ifndef CABLE_REGISTRY_H
#define CABLE_REGISTRY_H

#include "slice.h"

#include <stdbool.h>
#include <stddef.h>

struct registry;

struct registry *registry_create(size_t capacity);
void registry_destroy(struct registry *reg);
void *registry_find(const struct registry *reg, struct slice name);
bool registry_insert(struct registry *reg, struct slice name, void *value);
void registry_remove(struct registry *reg, struct slice name);

#endif
