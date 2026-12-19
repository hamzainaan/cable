# cable Python client

A small, complete client for cable. Use it as a library, or read it to learn
how to write a client in another language.

## Install

```bash
pip install ./clients/python
```

It needs Python 3.11 or newer and the `cryptography` package.
Use a virtual environment if your system asks for one.

## Chat

```bash
python3 examples/chat.py relay.example.com alice
```

| Command        | What it does                               |
| -------------- | ------------------------------------------ |
| `/open <name>` | build a tunnel to someone                  |
| `/me`          | show your fingerprint                      |
| `/burn`        | forget all tunnel keys and clear the screen |
| `/quit`        | leave                                      |

Anything else you type goes to the person you talk to.

## Library

```python
import asyncio
from cable import Client, Message, Secured


async def main():
    async with await Client.connect("relay.example.com", "alice") as client:
        print("my fingerprint:", client.fingerprint)
        await client.open("bob")
        async for event in client.events():
            if isinstance(event, Secured):
                print("tunnel ready, bob's fingerprint:", event.fingerprint)
                await client.send("bob", b"hello")
            elif isinstance(event, Message):
                print(event.peer, "says", event.data)


asyncio.run(main())
```

`send` returns the message id. Call `typing(peer)` while the user types.
The client sends delivery receipts for you.

### Events

| Event                       | Meaning                                    |
| --------------------------- | ------------------------------------------ |
| `Secured(peer, fingerprint)` | a tunnel is ready                          |
| `Message(peer, data)`        | data arrived through a tunnel              |
| `Typing(peer)`               | the peer is typing                         |
| `Delivered(peer, id)`        | the peer got the message with this id      |
| `Unreachable(peer, reason)`  | the peer is offline or busy                |
| `Rejected(peer, reason)`     | data was dropped because it failed a check |

## Files

| File                | Job                                  |
| ------------------- | ------------------------------------ |
| `cable/frames.py`   | relay frames, byte by byte           |
| `cable/relay.py`    | TLS connection to the relay          |
| `cable/tunnel.py`   | handshake and encryption             |
| `cable/client.py`   | ties the relay and tunnels together  |
| `examples/chat.py`  | a small console chat                 |
