#include "log.h"

#include <stdarg.h>
#include <stdio.h>

void log_print(const char *format, ...)
{
    va_list args;
    va_start(args, format);
    fputs("cable-relay: ", stderr);
    vfprintf(stderr, format, args);
    fputc('\n', stderr);
    va_end(args);
}
