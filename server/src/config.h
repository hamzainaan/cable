#ifndef CABLE_CONFIG_H
#define CABLE_CONFIG_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

struct config {
    uint16_t port;
    const char *cert;
    const char *key;
    size_t max_clients;
    size_t max_per_ip;
};

bool config_parse(int argc, char **argv, struct config *config);

#endif
