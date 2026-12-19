#include "relay.h"
#include "conn.h"
#include "frame.h"
#include "log.h"
#include "registry.h"
#include "tls.h"

#include <errno.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <stdlib.h>
#include <string.h>
#include <sys/epoll.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>

enum {
    HELLO_TIMEOUT = 10,
    IDLE_TIMEOUT = 90,
    QUEUE_LIMIT = 4 * 1024 * 1024,
    READ_ROUNDS = 16,
    EVENT_BATCH = 256,
    ADDR_LEN = 16,
};

struct peer {
    struct peer *prev;
    struct peer *next;
    struct conn conn;
    uint8_t addr[ADDR_LEN];
    uint8_t name[NAME_MAX_LEN];
    uint8_t name_len;
    uint32_t events;
    bool closing;
    bool dead;
    time_t opened;
    time_t seen;
};

struct relay {
    const struct config *config;
    SSL_CTX *tls;
    struct registry *names;
    struct peer *peers;
    struct peer *graveyard;
    size_t count;
    int epoll;
    int listener;
    time_t now;
};

static time_t monotonic(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec;
}

static struct slice peer_name(const struct peer *peer)
{
    return (struct slice){peer->name, peer->name_len};
}

static void unregister(struct relay *relay, struct peer *peer)
{
    if (peer->name_len == 0)
        return;
    registry_remove(relay->names, peer_name(peer));
    peer->name_len = 0;
}

static void drop(struct relay *relay, struct peer *peer)
{
    if (peer->dead)
        return;
    peer->dead = true;
    unregister(relay, peer);
    if (peer->prev)
        peer->prev->next = peer->next;
    else
        relay->peers = peer->next;
    if (peer->next)
        peer->next->prev = peer->prev;
    peer->next = relay->graveyard;
    relay->graveyard = peer;
    relay->count--;
}

static void bury(struct relay *relay)
{
    while (relay->graveyard) {
        struct peer *peer = relay->graveyard;
        relay->graveyard = peer->next;
        conn_free(&peer->conn);
        free(peer);
    }
}

static void watch(struct relay *relay, struct peer *peer)
{
    if (peer->dead)
        return;
    bool pending = buffer_size(&peer->conn.out) > 0 || peer->conn.want_write;
    if (peer->closing && !pending) {
        drop(relay, peer);
        return;
    }

    uint32_t events = (peer->closing ? 0 : EPOLLIN) | (pending ? EPOLLOUT : 0);
    if (events == peer->events)
        return;
    struct epoll_event event = {.events = events, .data.ptr = peer};
    if (epoll_ctl(relay->epoll, EPOLL_CTL_MOD, peer->conn.fd, &event) != 0) {
        drop(relay, peer);
        return;
    }
    peer->events = events;
}

static bool queue(struct relay *relay, struct peer *peer, uint8_t type, const struct slice *parts,
                  size_t count)
{
    if (buffer_size(&peer->conn.out) + frame_length(parts, count) > QUEUE_LIMIT)
        return false;
    if (!frame_write(&peer->conn.out, type, parts, count))
        return false;
    watch(relay, peer);
    return true;
}

static void reply(struct relay *relay, struct peer *peer, uint8_t type, const struct slice *parts,
                  size_t count)
{
    if (!queue(relay, peer, type, parts, count))
        drop(relay, peer);
}

static void refuse(struct relay *relay, struct peer *peer, uint8_t code, struct slice name)
{
    struct slice parts[] = {{&code, 1}, name};
    reply(relay, peer, FRAME_ERROR, parts, 2);
}

static void reject(struct relay *relay, struct peer *peer, uint8_t code)
{
    if (peer->dead)
        return;
    refuse(relay, peer, code, (struct slice){0});
    unregister(relay, peer);
    peer->closing = true;
    watch(relay, peer);
}

static uint8_t hello(struct relay *relay, struct peer *peer, const struct frame *frame)
{
    if (peer->name_len > 0 || frame->body.len < 1)
        return ERROR_BAD_FRAME;
    if (frame->body.data[0] != PROTOCOL_VERSION)
        return ERROR_BAD_VERSION;

    struct slice name = {frame->body.data + 1, frame->body.len - 1};
    if (!name_valid(name))
        return ERROR_BAD_NAME;
    if (registry_find(relay->names, name))
        return ERROR_NAME_TAKEN;
    if (!registry_insert(relay->names, name, peer)) {
        drop(relay, peer);
        return 0;
    }

    memcpy(peer->name, name.data, name.len);
    peer->name_len = (uint8_t)name.len;
    reply(relay, peer, FRAME_READY, NULL, 0);
    return 0;
}

static uint8_t send_to(struct relay *relay, struct peer *peer, const struct frame *frame)
{
    struct slice name;
    struct slice payload;
    if (peer->name_len == 0 || !frame_address(frame, &name, &payload))
        return ERROR_BAD_FRAME;

    struct peer *target = registry_find(relay->names, name);
    if (!target) {
        refuse(relay, peer, ERROR_NOT_FOUND, name);
        return 0;
    }

    struct slice parts[] = {{&peer->name_len, 1}, peer_name(peer), payload};
    if (!queue(relay, target, FRAME_DELIVER, parts, 3))
        refuse(relay, peer, ERROR_BUSY, name);
    return 0;
}

static uint8_t ping(struct relay *relay, struct peer *peer, const struct frame *frame)
{
    if (frame->body.len > PING_MAX_LEN)
        return ERROR_BAD_FRAME;
    reply(relay, peer, FRAME_PONG, &frame->body, 1);
    return 0;
}

static uint8_t handle(struct relay *relay, struct peer *peer, const struct frame *frame)
{
    switch (frame->type) {
    case FRAME_HELLO:
        return hello(relay, peer, frame);
    case FRAME_SEND:
        return send_to(relay, peer, frame);
    case FRAME_PING:
        return ping(relay, peer, frame);
    default:
        return ERROR_BAD_FRAME;
    }
}

static bool dispatch(struct relay *relay, struct peer *peer)
{
    struct frame frame;
    size_t used = 0;
    enum parse_status status;
    struct buffer *in = &peer->conn.in;

    while ((status = frame_parse((struct slice){buffer_begin(in), buffer_size(in)}, &frame,
                                 &used)) == PARSE_DONE) {
        peer->seen = relay->now;
        uint8_t code = handle(relay, peer, &frame);
        buffer_consume(in, used);
        if (code)
            reject(relay, peer, code);
        if (peer->closing || peer->dead)
            return false;
    }
    if (status == PARSE_BAD) {
        reject(relay, peer, ERROR_BAD_FRAME);
        return false;
    }
    return true;
}

static void service(struct relay *relay, struct peer *peer)
{
    peer->conn.want_write = false;
    for (int round = 0; !peer->closing && round < READ_ROUNDS; round++) {
        enum conn_status status = conn_receive(&peer->conn);
        if (status == CONN_FAILED) {
            drop(relay, peer);
            return;
        }
        if (status == CONN_WAIT || !dispatch(relay, peer))
            break;
    }
    if (peer->dead)
        return;
    if (conn_flush(&peer->conn) == CONN_FAILED) {
        drop(relay, peer);
        return;
    }
    watch(relay, peer);
}

static void address(const struct sockaddr_storage *sa, uint8_t out[ADDR_LEN])
{
    static const uint8_t mapped[12] = {0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0xff, 0xff};
    if (sa->ss_family == AF_INET6) {
        memcpy(out, &((const struct sockaddr_in6 *)sa)->sin6_addr, ADDR_LEN);
        return;
    }
    memcpy(out, mapped, sizeof mapped);
    memcpy(out + sizeof mapped, &((const struct sockaddr_in *)sa)->sin_addr, 4);
}

static size_t sharing(const struct relay *relay, const uint8_t addr[ADDR_LEN])
{
    size_t count = 0;
    for (const struct peer *peer = relay->peers; peer; peer = peer->next)
        count += memcmp(peer->addr, addr, ADDR_LEN) == 0;
    return count;
}

static void admit(struct relay *relay, int fd, const uint8_t addr[ADDR_LEN])
{
    if (relay->count >= relay->config->max_clients ||
        sharing(relay, addr) >= relay->config->max_per_ip) {
        close(fd);
        return;
    }

    struct peer *peer = calloc(1, sizeof *peer);
    if (!peer) {
        close(fd);
        return;
    }
    if (!conn_init(&peer->conn, relay->tls, fd)) {
        free(peer);
        return;
    }

    int one = 1;
    setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof one);
    struct epoll_event event = {.events = EPOLLIN, .data.ptr = peer};
    if (epoll_ctl(relay->epoll, EPOLL_CTL_ADD, fd, &event) != 0) {
        conn_free(&peer->conn);
        free(peer);
        return;
    }

    memcpy(peer->addr, addr, ADDR_LEN);
    peer->events = EPOLLIN;
    peer->opened = relay->now;
    peer->seen = relay->now;
    peer->next = relay->peers;
    if (relay->peers)
        relay->peers->prev = peer;
    relay->peers = peer;
    relay->count++;
}

static void accept_all(struct relay *relay)
{
    for (;;) {
        struct sockaddr_storage sa;
        socklen_t len = sizeof sa;
        int fd =
            accept4(relay->listener, (struct sockaddr *)&sa, &len, SOCK_NONBLOCK | SOCK_CLOEXEC);
        if (fd >= 0) {
            uint8_t addr[ADDR_LEN];
            address(&sa, addr);
            admit(relay, fd, addr);
        } else if (errno != EINTR && errno != ECONNABORTED) {
            return;
        }
    }
}

static void expire(struct relay *relay)
{
    struct peer *next;
    for (struct peer *peer = relay->peers; peer; peer = next) {
        next = peer->next;
        bool silent = relay->now - peer->seen > IDLE_TIMEOUT;
        bool anonymous =
            peer->name_len == 0 && !peer->closing && relay->now - peer->opened > HELLO_TIMEOUT;
        if (silent || anonymous)
            drop(relay, peer);
    }
}

static void reload(struct relay *relay)
{
    SSL_CTX *tls = tls_create(relay->config->cert, relay->config->key);
    if (!tls) {
        log_print("keeping the previous certificate");
        return;
    }
    SSL_CTX_free(relay->tls);
    relay->tls = tls;
    log_print("certificate reloaded");
}

static int bind_socket(int family, const struct sockaddr *sa, socklen_t len)
{
    int fd = socket(family, SOCK_STREAM | SOCK_NONBLOCK | SOCK_CLOEXEC, 0);
    if (fd < 0)
        return -1;
    int one = 1;
    int zero = 0;
    setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one);
    if (family == AF_INET6)
        setsockopt(fd, IPPROTO_IPV6, IPV6_V6ONLY, &zero, sizeof zero);
    if (bind(fd, sa, len) == 0 && listen(fd, SOMAXCONN) == 0)
        return fd;
    int error = errno;
    close(fd);
    errno = error;
    return -1;
}

static int open_listener(uint16_t port)
{
    struct sockaddr_in6 v6 = {.sin6_family = AF_INET6, .sin6_port = htons(port)};
    int fd = bind_socket(AF_INET6, (const struct sockaddr *)&v6, sizeof v6);
    if (fd >= 0 || errno != EAFNOSUPPORT)
        return fd;
    struct sockaddr_in v4 = {.sin_family = AF_INET, .sin_port = htons(port)};
    return bind_socket(AF_INET, (const struct sockaddr *)&v4, sizeof v4);
}

static bool setup(struct relay *relay)
{
    relay->tls = tls_create(relay->config->cert, relay->config->key);
    if (!relay->tls)
        return false;
    relay->names = registry_create(relay->config->max_clients);
    if (!relay->names) {
        log_print("out of memory");
        return false;
    }
    relay->listener = open_listener(relay->config->port);
    if (relay->listener < 0) {
        log_print("cannot listen on port %u: %s", relay->config->port, strerror(errno));
        return false;
    }
    relay->epoll = epoll_create1(EPOLL_CLOEXEC);
    struct epoll_event event = {.events = EPOLLIN, .data.ptr = NULL};
    if (relay->epoll < 0 || epoll_ctl(relay->epoll, EPOLL_CTL_ADD, relay->listener, &event) != 0) {
        log_print("cannot start the event loop: %s", strerror(errno));
        return false;
    }
    return true;
}

static void loop(struct relay *relay, struct signals *signals)
{
    struct epoll_event events[EVENT_BATCH];
    time_t swept = relay->now;
    while (!signals->stop) {
        int count = epoll_wait(relay->epoll, events, EVENT_BATCH, 1000);
        if (count < 0 && errno != EINTR) {
            log_print("event loop failed: %s", strerror(errno));
            return;
        }
        relay->now = monotonic();
        if (signals->reload) {
            signals->reload = 0;
            reload(relay);
        }
        for (int i = 0; i < count; i++) {
            struct peer *peer = events[i].data.ptr;
            if (!peer)
                accept_all(relay);
            else if (!peer->dead)
                service(relay, peer);
        }
        if (relay->now != swept) {
            swept = relay->now;
            expire(relay);
        }
        bury(relay);
    }
}

static void teardown(struct relay *relay)
{
    while (relay->peers)
        drop(relay, relay->peers);
    bury(relay);
    if (relay->epoll >= 0)
        close(relay->epoll);
    if (relay->listener >= 0)
        close(relay->listener);
    registry_destroy(relay->names);
    SSL_CTX_free(relay->tls);
}

bool relay_run(const struct config *config, struct signals *signals)
{
    struct relay relay = {.config = config, .epoll = -1, .listener = -1, .now = monotonic()};
    bool ready = setup(&relay);
    if (ready) {
        log_print("listening on port %u", config->port);
        loop(&relay, signals);
        log_print("stopped");
    }
    teardown(&relay);
    return ready;
}
