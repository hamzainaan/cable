import argparse
import asyncio
import sys
import threading

from cable import (
    PORT,
    CableError,
    Client,
    Message,
    Rejected,
    Secured,
    Unreachable,
    secure_context,
)

HELP = "commands: /open <name>  /burn  /me  /help  /quit"


class Chat:
    def __init__(self, client: Client):
        self.client = client
        self.peer: str | None = None
        self.known: dict[str, str] = {}

    async def listen(self) -> None:
        async for event in self.client.events():
            match event:
                case Secured(peer, fingerprint):
                    if self.known.get(peer, fingerprint) != fingerprint:
                        print(f"! warning: {peer} has a new fingerprint")
                    self.known[peer] = fingerprint
                    self.peer = peer
                    print(f"# tunnel to {peer} is ready, their fingerprint is {fingerprint}")
                case Message(peer, data):
                    print(f"{peer}: {data.decode(errors='replace')}")
                case Unreachable(peer, reason):
                    print(f"! {peer} is {reason}")
                case Rejected(peer, reason):
                    print(f"! dropped data from {peer}: {reason}")

    async def handle(self, line: str) -> None:
        command, _, argument = line.partition(" ")
        match command:
            case "/open":
                self.peer = argument.strip()
                await self.client.open(self.peer)
                print(f"# offer sent to {self.peer}")
            case "/burn":
                self.client.burn()
                self.peer = None
                print("\033c# all tunnel keys are gone")
            case "/me":
                print(f"# your fingerprint is {self.client.fingerprint}")
            case "/help":
                print(HELP)
            case _ if self.peer and self.client.secured(self.peer):
                await self.client.send(self.peer, line.encode())
            case _:
                print("! open a tunnel first: /open <name>")


def read_lines(loop: asyncio.AbstractEventLoop, lines: asyncio.Queue) -> None:
    for line in sys.stdin:
        loop.call_soon_threadsafe(lines.put_nowait, line.strip())
    loop.call_soon_threadsafe(lines.put_nowait, None)


async def run(args: argparse.Namespace) -> None:
    context = secure_context(args.cafile)
    async with await Client.connect(args.host, args.name, args.port, context=context) as client:
        print(f"# connected as {args.name}, your fingerprint is {client.fingerprint}")
        print(HELP)
        chat = Chat(client)
        lines: asyncio.Queue[str | None] = asyncio.Queue()
        loop = asyncio.get_running_loop()
        threading.Thread(target=read_lines, args=(loop, lines), daemon=True).start()
        listener = asyncio.create_task(chat.listen())
        listener.add_done_callback(lambda _: lines.put_nowait(None))

        while (line := await lines.get()) is not None and line != "/quit":
            if line:
                try:
                    await chat.handle(line)
                except (CableError, ValueError) as error:
                    print(f"! {error}")

        if listener.done() and not listener.cancelled() and listener.exception():
            print(f"! connection lost: {listener.exception()}")
        listener.cancel()


def main() -> None:
    parser = argparse.ArgumentParser(description="A small end-to-end encrypted chat over cable.")
    parser.add_argument("host", help="relay domain, for example relay.example.com")
    parser.add_argument("name", help="your name on the relay")
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--cafile", help="trust this certificate file, for testing")
    try:
        asyncio.run(run(parser.parse_args()))
    except KeyboardInterrupt:
        pass
    except (CableError, OSError) as error:
        sys.exit(f"! {error}")


if __name__ == "__main__":
    main()
