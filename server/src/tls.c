#include "tls.h"
#include "log.h"

#include <openssl/err.h>
#include <stdbool.h>

static const char *const HYBRID_GROUPS = "X25519MLKEM768:X25519:secp256r1";
static const char *const CLASSIC_GROUPS = "X25519:secp256r1";

static void report(const char *what)
{
    char reason[256];
    ERR_error_string_n(ERR_get_error(), reason, sizeof reason);
    log_print("%s: %s", what, reason);
    ERR_clear_error();
}

static bool load_identity(SSL_CTX *ctx, const char *cert, const char *key)
{
    return SSL_CTX_use_certificate_chain_file(ctx, cert) == 1 &&
           SSL_CTX_use_PrivateKey_file(ctx, key, SSL_FILETYPE_PEM) == 1 &&
           SSL_CTX_check_private_key(ctx) == 1;
}

SSL_CTX *tls_create(const char *cert, const char *key)
{
    SSL_CTX *ctx = SSL_CTX_new(TLS_server_method());
    if (!ctx) {
        report("cannot create tls context");
        return NULL;
    }

    SSL_CTX_set_min_proto_version(ctx, TLS1_3_VERSION);
    SSL_CTX_set_session_cache_mode(ctx, SSL_SESS_CACHE_OFF);
    SSL_CTX_set_num_tickets(ctx, 0);
    SSL_CTX_set_mode(ctx, SSL_MODE_ENABLE_PARTIAL_WRITE | SSL_MODE_ACCEPT_MOVING_WRITE_BUFFER |
                              SSL_MODE_RELEASE_BUFFERS);
    if (SSL_CTX_set1_groups_list(ctx, HYBRID_GROUPS) != 1) {
        ERR_clear_error();
        SSL_CTX_set1_groups_list(ctx, CLASSIC_GROUPS);
    }

    if (load_identity(ctx, cert, key))
        return ctx;
    report("cannot load certificate");
    SSL_CTX_free(ctx);
    return NULL;
}
