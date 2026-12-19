#include "registry.h"

#include <stdlib.h>
#include <string.h>

struct entry {
    struct entry *next;
    void *value;
    size_t len;
    uint8_t name[];
};

struct registry {
    size_t mask;
    struct entry **buckets;
};

static size_t hash(struct slice name)
{
    uint64_t h = 14695981039346656037ULL;
    for (size_t i = 0; i < name.len; i++) {
        h ^= name.data[i];
        h *= 1099511628211ULL;
    }
    return (size_t)h;
}

static struct entry **locate(const struct registry *reg, struct slice name)
{
    struct entry **slot = &reg->buckets[hash(name) & reg->mask];
    while (*slot && ((*slot)->len != name.len || memcmp((*slot)->name, name.data, name.len) != 0))
        slot = &(*slot)->next;
    return slot;
}

struct registry *registry_create(size_t capacity)
{
    size_t buckets = 16;
    while (buckets < capacity * 2)
        buckets *= 2;

    struct registry *reg = malloc(sizeof *reg);
    if (!reg)
        return NULL;
    reg->mask = buckets - 1;
    reg->buckets = calloc(buckets, sizeof *reg->buckets);
    if (!reg->buckets) {
        free(reg);
        return NULL;
    }
    return reg;
}

void registry_destroy(struct registry *reg)
{
    if (!reg)
        return;
    for (size_t i = 0; i <= reg->mask; i++) {
        struct entry *entry = reg->buckets[i];
        while (entry) {
            struct entry *next = entry->next;
            free(entry);
            entry = next;
        }
    }
    free(reg->buckets);
    free(reg);
}

void *registry_find(const struct registry *reg, struct slice name)
{
    struct entry *entry = *locate(reg, name);
    return entry ? entry->value : NULL;
}

bool registry_insert(struct registry *reg, struct slice name, void *value)
{
    struct entry **slot = locate(reg, name);
    if (*slot)
        return false;
    struct entry *entry = malloc(sizeof *entry + name.len);
    if (!entry)
        return false;
    entry->next = NULL;
    entry->value = value;
    entry->len = name.len;
    memcpy(entry->name, name.data, name.len);
    *slot = entry;
    return true;
}

void registry_remove(struct registry *reg, struct slice name)
{
    struct entry **slot = locate(reg, name);
    struct entry *entry = *slot;
    if (!entry)
        return;
    *slot = entry->next;
    free(entry);
}
