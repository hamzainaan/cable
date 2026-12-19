#ifndef CABLE_LOG_H
#define CABLE_LOG_H

void log_print(const char *format, ...) __attribute__((format(printf, 1, 2)));

#endif
