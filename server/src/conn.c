#include "conn.h"

#include <openssl/err.h>
#include <unistd.h>

enum { READ_CHUNK = 16384 };

static enum conn_status settle(struct conn *conn, int result)
{
    switch (SSL_get_error(conn->ssl, result)) {
    case SSL_ERROR_WANT_READ:
        return CONN_WAIT;
    case SSL_ERROR_WANT_WRITE:
        conn->want_write = true;
        return CONN_WAIT;
    case SSL_ERROR_ZERO_RETURN:
        return CONN_FAILED;
    default:
        conn->broken = true;
        ERR_clear_error();
        return CONN_FAILED;
    }
}

bool conn_init(struct conn *conn, SSL_CTX *ctx, int fd)
{
    *conn = (struct conn){.fd = fd};
    conn->ssl = SSL_new(ctx);
    if (conn->ssl && SSL_set_fd(conn->ssl, fd) == 1) {
        SSL_set_accept_state(conn->ssl);
        return true;
    }
    SSL_free(conn->ssl);
    close(fd);
    ERR_clear_error();
    return false;
}

void conn_free(struct conn *conn)
{
    if (!conn->broken && SSL_is_init_finished(conn->ssl))
        SSL_shutdown(conn->ssl);
    SSL_free(conn->ssl);
    close(conn->fd);
    buffer_release(&conn->in);
    buffer_release(&conn->out);
    ERR_clear_error();
}

enum conn_status conn_receive(struct conn *conn)
{
    ERR_clear_error();
    if (!SSL_is_init_finished(conn->ssl)) {
        int result = SSL_do_handshake(conn->ssl);
        if (result != 1)
            return settle(conn, result);
    }

    uint8_t chunk[READ_CHUNK];
    size_t got = 0;
    int result = SSL_read_ex(conn->ssl, chunk, sizeof chunk, &got);
    if (result != 1)
        return settle(conn, result);
    return buffer_append(&conn->in, chunk, got) ? CONN_OK : CONN_FAILED;
}

enum conn_status conn_flush(struct conn *conn)
{
    ERR_clear_error();
    while (buffer_size(&conn->out) > 0) {
        size_t sent = 0;
        int result =
            SSL_write_ex(conn->ssl, buffer_begin(&conn->out), buffer_size(&conn->out), &sent);
        if (result != 1)
            return settle(conn, result);
        buffer_consume(&conn->out, sent);
    }
    return CONN_OK;
}
