#ifndef CABLE_CONN_H
#define CABLE_CONN_H

#include "buffer.h"

#include <openssl/ssl.h>
#include <stdbool.h>

enum conn_status {
    CONN_OK,
    CONN_WAIT,
    CONN_FAILED,
};

struct conn {
    int fd;
    SSL *ssl;
    struct buffer in;
    struct buffer out;
    bool want_write;
    bool broken;
};

bool conn_init(struct conn *conn, SSL_CTX *ctx, int fd);
void conn_free(struct conn *conn);
enum conn_status conn_receive(struct conn *conn);
enum conn_status conn_flush(struct conn *conn);

#endif
