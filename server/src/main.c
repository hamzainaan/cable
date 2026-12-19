#include "config.h"
#include "relay.h"

#include <signal.h>

static struct signals signals;

static void on_stop(int sig)
{
    (void)sig;
    signals.stop = 1;
}

static void on_reload(int sig)
{
    (void)sig;
    signals.reload = 1;
}

static void handle(int sig, void (*handler)(int))
{
    struct sigaction action = {.sa_handler = handler};
    sigemptyset(&action.sa_mask);
    sigaction(sig, &action, NULL);
}

int main(int argc, char **argv)
{
    struct config config;
    if (!config_parse(argc, argv, &config))
        return 2;

    handle(SIGINT, on_stop);
    handle(SIGTERM, on_stop);
    handle(SIGHUP, on_reload);
    handle(SIGPIPE, SIG_IGN);
    return relay_run(&config, &signals) ? 0 : 1;
}
