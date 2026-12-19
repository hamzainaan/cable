#ifndef CABLE_TLS_H
#define CABLE_TLS_H

#include <openssl/ssl.h>

SSL_CTX *tls_create(const char *cert, const char *key);

#endif
