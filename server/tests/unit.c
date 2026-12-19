#include "../src/buffer.h"
#include "../src/frame.h"
#include "../src/registry.h"

#include <stdio.h>
#include <string.h>

static int failures;

#define CHECK(cond)                                                                                \
    do {                                                                                           \
        if (!(cond)) {                                                                             \
            fprintf(stderr, "%s:%d: %s\n", __FILE__, __LINE__, #cond);                             \
            failures++;                                                                            \
        }                                                                                          \
    } while (0)

static struct slice text(const char *value)
{
    return (struct slice){(const uint8_t *)value, strlen(value)};
}

static void test_buffer(void)
{
    struct buffer buf = {0};
    CHECK(buffer_size(&buf) == 0);
    CHECK(buffer_begin(&buf) == NULL);
    CHECK(buffer_append(&buf, "hello", 5));
    CHECK(buffer_append(&buf, " world", 6));
    CHECK(buffer_size(&buf) == 11);
    buffer_consume(&buf, 6);
    CHECK(memcmp(buffer_begin(&buf), "world", 5) == 0);

    static uint8_t big[20000];
    CHECK(buffer_append(&buf, big, sizeof big));
    CHECK(buffer_size(&buf) == 5 + sizeof big);
    buffer_consume(&buf, buffer_size(&buf));
    CHECK(buf.data == NULL);
    buffer_release(&buf);
}

static void test_names(void)
{
    CHECK(name_valid(text("alice")));
    CHECK(name_valid(text("a.b_c-9")));
    CHECK(!name_valid(text("")));
    CHECK(!name_valid(text("Alice")));
    CHECK(!name_valid(text("al ice")));
    CHECK(!name_valid(text("abcdefghijklmnopqrstuvwxyz0123456")));
    CHECK(name_valid(text("abcdefghijklmnopqrstuvwxyz012345")));
}

static void test_parse(void)
{
    struct frame frame;
    size_t used = 0;
    const uint8_t ping[] = {0, 0, 0, 3, FRAME_PING, 'h', 'i', 0xff};

    CHECK(frame_parse((struct slice){ping, 3}, &frame, &used) == PARSE_MORE);
    CHECK(frame_parse((struct slice){ping, 6}, &frame, &used) == PARSE_MORE);
    CHECK(frame_parse((struct slice){ping, sizeof ping}, &frame, &used) == PARSE_DONE);
    CHECK(used == 7);
    CHECK(frame.type == FRAME_PING);
    CHECK(frame.body.len == 2 && memcmp(frame.body.data, "hi", 2) == 0);

    const uint8_t empty[] = {0, 0, 0, 0};
    CHECK(frame_parse((struct slice){empty, sizeof empty}, &frame, &used) == PARSE_BAD);
    const uint8_t huge[] = {0, 2, 0, 0, FRAME_SEND};
    CHECK(frame_parse((struct slice){huge, sizeof huge}, &frame, &used) == PARSE_BAD);
}

static void test_address(void)
{
    struct slice name;
    struct slice payload;
    const uint8_t good[] = {3, 'b', 'o', 'b', 1, 2, 3};
    struct frame frame = {FRAME_SEND, {good, sizeof good}};
    CHECK(frame_address(&frame, &name, &payload));
    CHECK(name.len == 3 && memcmp(name.data, "bob", 3) == 0);
    CHECK(payload.len == 3 && payload.data[0] == 1);

    const uint8_t short_name[] = {9, 'b', 'o', 'b'};
    frame.body = (struct slice){short_name, sizeof short_name};
    CHECK(!frame_address(&frame, &name, &payload));

    const uint8_t no_name[] = {0, 1};
    frame.body = (struct slice){no_name, sizeof no_name};
    CHECK(!frame_address(&frame, &name, &payload));

    frame.body = (struct slice){NULL, 0};
    CHECK(!frame_address(&frame, &name, &payload));
}

static void test_write(void)
{
    struct buffer out = {0};
    uint8_t code = ERROR_NOT_FOUND;
    struct slice parts[] = {{&code, 1}, text("bob")};
    CHECK(frame_write(&out, FRAME_ERROR, parts, 2));
    const uint8_t expected[] = {0, 0, 0, 5, FRAME_ERROR, ERROR_NOT_FOUND, 'b', 'o', 'b'};
    CHECK(buffer_size(&out) == sizeof expected);
    CHECK(memcmp(buffer_begin(&out), expected, sizeof expected) == 0);
    CHECK(frame_write(&out, FRAME_READY, NULL, 0));
    CHECK(buffer_size(&out) == sizeof expected + 5);
    buffer_release(&out);
}

static void test_registry(void)
{
    struct registry *reg = registry_create(4);
    int alice = 1;
    int bob = 2;
    CHECK(reg != NULL);
    CHECK(registry_insert(reg, text("alice"), &alice));
    CHECK(registry_insert(reg, text("bob"), &bob));
    CHECK(!registry_insert(reg, text("alice"), &bob));
    CHECK(registry_find(reg, text("alice")) == &alice);
    CHECK(registry_find(reg, text("bob")) == &bob);
    CHECK(registry_find(reg, text("carol")) == NULL);
    registry_remove(reg, text("alice"));
    registry_remove(reg, text("alice"));
    CHECK(registry_find(reg, text("alice")) == NULL);
    CHECK(registry_find(reg, text("bob")) == &bob);

    char name[16];
    for (int i = 0; i < 500; i++) {
        snprintf(name, sizeof name, "n%d", i);
        CHECK(registry_insert(reg, text(name), &alice));
    }
    CHECK(registry_find(reg, text("n499")) == &alice);
    registry_destroy(reg);
}

int main(void)
{
    test_buffer();
    test_names();
    test_parse();
    test_address();
    test_write();
    test_registry();
    if (failures) {
        fprintf(stderr, "%d check(s) failed\n", failures);
        return 1;
    }
    puts("all tests passed");
    return 0;
}
