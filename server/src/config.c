#include "config.h"

#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

static const char *const USAGE = "usage: cable-relay -c cert.pem -k key.pem [-p port] "
                                 "[-m max_clients] [-i max_per_ip]\n";

static bool number(const char *text, long min, long max, long *out)
{
    char *end = NULL;
    errno = 0;
    long value = strtol(text, &end, 10);
    if (errno != 0 || end == text || *end != '\0' || value < min || value > max)
        return false;
    *out = value;
    return true;
}

static bool apply(struct config *config, int option, const char *value)
{
    long n = 0;
    switch (option) {
    case 'c':
        config->cert = value;
        return true;
    case 'k':
        config->key = value;
        return true;
    case 'p':
        if (!number(value, 1, 65535, &n))
            return false;
        config->port = (uint16_t)n;
        return true;
    case 'm':
        if (!number(value, 1, 100000, &n))
            return false;
        config->max_clients = (size_t)n;
        return true;
    case 'i':
        if (!number(value, 1, 100000, &n))
            return false;
        config->max_per_ip = (size_t)n;
        return true;
    default:
        return false;
    }
}

bool config_parse(int argc, char **argv, struct config *config)
{
    *config = (struct config){.port = 14770, .max_clients = 1024, .max_per_ip = 8};
    int option;
    while ((option = getopt(argc, argv, "c:k:p:m:i:")) != -1) {
        if (!apply(config, option, optarg)) {
            fputs(USAGE, stderr);
            return false;
        }
    }
    if (optind != argc || !config->cert || !config->key) {
        fputs(USAGE, stderr);
        return false;
    }
    return true;
}
