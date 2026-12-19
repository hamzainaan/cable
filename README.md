<p align="center">
  <img src="docs/logo.png" alt="cable" width="320">
</p>

<p align="center"><strong>Simply, two clients and one connection. A simple cable.</strong></p>

cable lets two people talk through a server that cannot read what they say.

You run a small relay on your own server. Clients connect to it, find each other by name,
and build an end-to-end encrypted tunnel. The relay only passes sealed bytes from one
client to the other. It stores nothing and logs no names or addresses.

## How it works

```
  alice                    relay                     bob
    |  ---- TLS 1.3 ---->    |    <---- TLS 1.3 ----   |
    |                        |                         |
    |  ======== end-to-end tunnel (relay is blind) ==== |
```

1. Each client opens a TLS 1.3 connection to the relay and picks a name.
2. Alice sends Bob a signed offer. Bob answers with a signed accept.
3. Both now share keys the relay never sees.
4. Alice and Bob compare fingerprints once, by phone or in person.
   If they match, nobody is in the middle.

The tunnel uses post-quantum and classic cryptography together:
ML-KEM-768 with X25519 for keys, ML-DSA-65 for signatures, AES-256-GCM for data.
Even the TLS link to the relay prefers the hybrid X25519MLKEM768 key exchange.

## What the relay can and cannot see

| The relay sees                    | The relay never sees      |
| --------------------------------- | ------------------------- |
| that a client is online           | message content           |
| the names that talk to each other | tunnel keys               |
| message sizes and times           | who the people really are |

Names are only addresses. Fingerprints are identities. Always check fingerprints.

## Quick start

### 1. Set up a relay

You need a Linux server with systemd and a domain name that points to it.

```bash
git clone https://github.com/hamzainaan/cable.git
cd cable
sudo ./install.sh
```

The script asks a few questions, then builds the relay, gets a TLS certificate,
opens the firewall and starts the service. Details: [docs/server.md](docs/server.md).

No server? Pick one from the [public relay list](https://hamzainaan.github.io/cable/),
or list your own there. See [docs/relay-list.md](docs/relay-list.md).

### 2. Connect two clients

The Python reference client includes a small chat program.

```bash
pip install ./clients/python
python3 clients/python/examples/chat.py relay.example.com alice
```

In another terminal or on another computer:

```bash
python3 clients/python/examples/chat.py relay.example.com bob
```

Then type `/open bob` in Alice's chat. Compare the fingerprints. Start talking.

Prefer a browser? Run the web client and chat in a page:

```bash
python3 clients/web/server.py relay.example.com
```

## Build your own client

A client can be written for any platform: a phone app, a desktop app, a bot.
It needs only a TLS 1.3 socket and a few common crypto primitives.

- [docs/relay-api.md](docs/relay-api.md) explains how to talk to the relay.
- [docs/tunnel.md](docs/tunnel.md) explains how to build the encrypted tunnel.
- [clients/python](clients/python) is a small, complete example.
- [clients/web](clients/web) shows how to put a browser page on top of it.

## Repository

| Path             | What it is                                |
| ---------------- | ----------------------------------------- |
| `server/`        | the relay, written in C with OpenSSL      |
| `install.sh`     | one script that sets up a relay           |
| `clients/python` | reference client library and a chat demo  |
| `clients/web`    | browser chat that runs on your computer   |
| `site/`          | the public relay list page                |
| `scripts/`       | a checker for the relay list              |
| `docs/`          | relay API, tunnel design and server guide |

## Principles

- **Simple.** Small code that one person can read in an afternoon.
- **Reliable.** Few moving parts, strict limits, no surprises.
- **Transparent.** Every byte on the wire is documented.
- **Open.** MIT licensed. Run it, read it, change it.

## Security

See [SECURITY.md](SECURITY.md) for what cable protects against and how to report a problem.

## License

[MIT](LICENSE)
