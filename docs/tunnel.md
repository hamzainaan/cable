# Tunnel

The tunnel is the end-to-end encryption between two clients. It lives inside the
`payload` of SEND and DELIVER frames (see [relay-api.md](relay-api.md)). The relay
never sees its keys.

## Building blocks

| Job                 | Algorithm                       |
| ------------------- | ------------------------------- |
| identity signatures | ML-DSA-65 (FIPS 204)            |
| key exchange        | ML-KEM-768 (FIPS 203) + X25519  |
| key derivation      | HKDF-SHA-256                    |
| data encryption     | AES-256-GCM                     |
| hashing             | SHA-256                         |

ML-KEM and ML-DSA protect against future quantum computers. X25519 is a well-known
classic algorithm. Both are used together, so an attacker has to break both.

## Identity and fingerprint

Each client has an ML-DSA-65 key pair. This is its identity.
The reference client makes a new one every time it starts. A client may also
save it to keep the same fingerprint.

The fingerprint is the first 10 bytes of `SHA-256(identity public key)`, written as
upper-case hex in groups of four:

```
C157-6395-8B06-6628-8FD8
```

Two people should compare fingerprints over another channel, like a call.
If the fingerprints match, the tunnel is safe from anyone in the middle,
including the relay.

## Messages

The first byte of every payload says what it is.

| Kind   | Code   | Size        |
| ------ | ------ | ----------- |
| OFFER  | `0x01` | 6 478 bytes |
| ACCEPT | `0x02` | 6 382 bytes |
| DATA   | `0x03` | 25 bytes or more |

### OFFER

Sent by the client that starts the tunnel (the initiator).

```
0x01 | identity (1952) | x25519 share (32) | ml-kem key (1184) | signature (3309)
```

- `identity` is the ML-DSA-65 public key.
- `x25519 share` and `ml-kem key` are new, one-time public keys.
- `signature` is ML-DSA-65 over every byte before it, with context `cable/1 offer`.

### ACCEPT

Sent back by the other client (the responder).

```
0x02 | identity (1952) | x25519 share (32) | ml-kem ciphertext (1088) | signature (3309)
```

- `ml-kem ciphertext` is the result of encapsulating to the offer's ML-KEM key.
- `signature` is ML-DSA-65 over `SHA-256(offer) || every byte before it`,
  with context `cable/1 accept`. This ties the accept to this exact offer.

### Keys

Both sides compute:

```
kem_secret = ML-KEM shared secret
dh_secret  = X25519(own share, other share)
salt       = SHA-256(offer || accept)
keys       = HKDF-SHA-256(ikm = kem_secret || dh_secret, salt, info = "cable/1 keys", 64 bytes)

initiator_key = keys[0..32]    used by the initiator to send
responder_key = keys[32..64]   used by the responder to send
```

Each direction has its own key.

### DATA

```
0x03 | counter (8, big-endian) | ciphertext + tag (16)
```

- `nonce` is 4 zero bytes followed by the 8 counter bytes.
- Additional data is the 9 header bytes (`0x03` and the counter).
- The sender starts the counter at 0 and adds 1 for every message.
- The receiver drops any message whose counter is not higher than the last good one.
  This stops replays. A gap is allowed, because the relay may drop a message when busy.

### Inside DATA

The first byte of the decrypted data says what it is.

| Kind     | Code   | Body                                      |
| -------- | ------ | ----------------------------------------- |
| MESSAGE  | `0x01` | the message, up to 65 510 bytes           |
| TYPING   | `0x02` | nothing                                   |
| RECEIVED | `0x03` | the counter of the DATA that carried a MESSAGE (8, big-endian) |

- Send RECEIVED as soon as you open a MESSAGE. It tells the sender the message arrived.
- Never answer TYPING or RECEIVED.
- Send TYPING at most every 3 seconds while the user types. Show it for about
  5 seconds, or until a MESSAGE arrives.
- Drop anything else.

The relay cannot tell these apart, because they are sealed like any message.

## Rules for clients

1. Check every signature. Drop the handshake if one fails.
2. Check sizes exactly. Drop anything with the wrong size.
3. If both sides send an OFFER at the same time, the offer with the smaller
   `x25519 share` (compared byte by byte) wins. The other side drops its own offer
   and answers. The winner ignores the other offer and waits for the accept.
4. A new OFFER from a peer replaces the old tunnel with that peer.
   Show the fingerprint again, and warn if it changed.
5. Delete one-time keys after the handshake. Delete tunnel keys when you are done.
6. Never reuse a counter with the same key. Start a new tunnel long before
   the counter could run out.
7. Show the fingerprint to the user and make comparing it easy.

## What the tunnel does not hide

- That two names are talking, and when.
- The size of each message. Pad your data if this matters.
  TYPING and RECEIVED are small, so their size can give them away.
