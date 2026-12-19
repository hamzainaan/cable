# Security

## What cable protects

- **Message content.** Only the two clients can read it. The relay cannot.
- **Message integrity.** Any change to a message is detected and the message is dropped.
- **Replays.** An old message sent again is dropped.
- **People in the middle.** Signed handshakes plus a fingerprint check stop
  anyone, including the relay, from sitting between two clients.
- **Future quantum attacks.** Keys come from ML-KEM-768 and X25519 together,
  and identities use ML-DSA-65.

## What cable does not protect

- **Metadata.** The relay knows which names talk, when, and how much.
- **Unchecked fingerprints.** If you never compare fingerprints, a dishonest relay
  could put itself in the middle.
- **Your device.** If a device is broken into, its messages are too.
- **Availability.** A relay can drop or delay messages.

## Design choices

- The relay never handles tunnel keys, so a hacked relay leaks no message content.
- The relay keeps nothing on disk and logs no names or addresses.
- Every limit is fixed and small: frame size, queue size, timeouts, connections.
- The relay is written in C with OpenSSL, built with hardening flags, and runs in a
  locked-down systemd sandbox.

## Reporting a problem

Please do not open a public issue for a security problem.
Use GitHub's private vulnerability reporting at
https://github.com/hamzainaan/cable/security instead.
Tell us what you found and how to reproduce it. We will answer as soon as we can.
