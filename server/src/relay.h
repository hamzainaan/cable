#ifndef CABLE_RELAY_H
#define CABLE_RELAY_H

#include "config.h"

#include <signal.h>
#include <stdbool.h>

struct signals {
    volatile sig_atomic_t stop;
    volatile sig_atomic_t reload;
};

bool relay_run(const struct config *config, struct signals *signals);

#endif
