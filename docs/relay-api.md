# Relay API

This is how a client talks to a cable relay. It is the only API the relay has.

The relay is a simple post office. A client says its name, then sends sealed
packets to other names. The relay does not open them.

## Connection

- Transport: TCP with **TLS 1.3**. Older TLS versions are refused.
- Default port: **14770**.
- The relay uses a normal public certificate, so check it like any HTTPS site.
- The relay prefers the hybrid post-quantum key exchange `X25519MLKEM768`.

## Frames

Everything on the connection is a frame:

```
+----------------+--------+-------------------+
| length: 4 bytes| type: 1| body: length - 1  |
+----------------+--------+-------------------+
```

- `length` is a big-endian unsigned number. It counts `type` and `body`.
- `length` is at least 1 and at most 65 570.
- A frame that breaks these rules closes the connection.

## Names

- 1 to 32 bytes.
- Only `a-z`, `0-9`, `.`, `_` and `-`.
- One name can be online only once.

A name is only an address. Anyone can take any free name. Use fingerprints
(see [tunnel.md](tunnel.md)) to know who is really on the other side.

## Client to relay

| Type   | Code   | Body                               |
| ------ | ------ | ---------------------------------- |
| HELLO  | `0x01` | `version (1)` + `name`             |
| SEND   | `0x02` | `name length (1)` + `name` + `payload` |
| PING   | `0x03` | up to 64 bytes of anything         |

- **HELLO** must be the first frame. The version is `1`.
- **SEND** passes `payload` to `name`. The payload can be up to 65 536 bytes.
- **PING** keeps the connection alive. The relay answers with PONG.

## Relay to client

| Type    | Code   | Body                                       |
| ------- | ------ | ------------------------------------------ |
| READY   | `0x81` | empty                                      |
| DELIVER | `0x82` | `name length (1)` + `sender name` + `payload` |
| PONG    | `0x83` | the same bytes the PING had                |
| ERROR   | `0x84` | `code (1)` + optional `name`               |

- **READY** answers a good HELLO. Now you can send.
- **DELIVER** carries a payload from another client. The sender name is set by
  the relay, so a client cannot fake it. A relay you do not trust still can,
  which is why the tunnel has its own signatures.

## Errors

| Code | Name        | Meaning                                     | Closes? |
| ---- | ----------- | ------------------------------------------- | ------- |
| 1    | BAD_FRAME   | the frame is broken or not allowed now      | yes     |
| 2    | BAD_VERSION | the HELLO version is not supported          | yes     |
| 3    | BAD_NAME    | the name breaks the name rules              | yes     |
| 4    | NAME_TAKEN  | someone else is online with this name       | yes     |
| 5    | NOT_FOUND   | nobody is online with the name you sent to  | no      |
| 6    | BUSY        | the receiver is too slow; payload dropped   | no      |

For codes 5 and 6 the error body also has the target name.
After a closing error the relay sends the error and then closes the connection.

## Limits

| Limit                                | Value         |
| ------------------------------------ | ------------- |
| time to send HELLO after connecting  | 10 seconds    |
| silence before the relay disconnects | 90 seconds    |
| payload size                         | 65 536 bytes  |
| data waiting for one slow client     | 4 MiB         |
| clients and connections per IP       | set by the server owner |

Send a PING every 30 seconds when there is nothing else to send.

## Example

Alice says hello:

```
00 00 00 07  01  01  61 6c 69 63 65
length 7     HELLO v1 "alice"
```

The relay answers:

```
00 00 00 01  81
length 1     READY
```

Alice sends two bytes `ca fe` to bob:

```
00 00 00 07  02  03 62 6f 62  ca fe
length 7     SEND  3 "bob"    payload
```

Bob receives:

```
00 00 00 09  82  05 61 6c 69 63 65  ca fe
length 9     DELIVER 5 "alice"      payload
```

## What the relay does not do

- It does not store messages. If the receiver is offline, you get NOT_FOUND.
- It does not list who is online.
- It does not read, check or change payloads.
- It does not log names, addresses or traffic.
