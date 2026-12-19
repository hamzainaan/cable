import asyncio
import ssl

from cable import (
    CableError,
    Client,
    Delivered,
    Event,
    Message,
    Rejected,
    Secured,
    Typing,
    Unreachable,
)

QUEUE_LIMIT = 1000


class Bridge:
    def __init__(self, host: str, port: int, context: ssl.SSLContext | None = None):
        self.defaults = {"host": host, "port": port}
        self._context = context
        self._client: Client | None = None
        self._relay: str | None = None
        self._forwarder: asyncio.Task | None = None
        self._peers: dict[str, str] = {}
        self._listeners: set[asyncio.Queue] = set()

    def subscribe(self) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(QUEUE_LIMIT)
        queue.put_nowait(self.snapshot())
        self._listeners.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue) -> None:
        self._listeners.discard(queue)

    def snapshot(self) -> dict:
        client = self._client
        return {
            "type": "state",
            "defaults": self.defaults,
            "name": client.name if client else None,
            "relay": self._relay if client else None,
            "fingerprint": client.fingerprint if client else None,
            "peers": dict(self._peers),
        }

    async def connect(self, host: str, port: int, name: str) -> None:
        await self.disconnect()
        client = await Client.connect(host, name, int(port), context=self._context)
        self._client = client
        self._relay = f"{host}:{port}"
        self._forwarder = asyncio.create_task(self._forward(client))
        self._publish(self.snapshot())

    async def disconnect(self) -> None:
        client, self._client = self._client, None
        if self._forwarder:
            self._forwarder.cancel()
            self._forwarder = None
        self._peers.clear()
        if client:
            await client.close()
            self._publish(self.snapshot())

    async def open(self, peer: str) -> None:
        await self._connected().open(peer)

    async def send(self, peer: str, text: str) -> dict:
        return {"id": await self._connected().send(peer, text.encode())}

    async def typing(self, peer: str) -> None:
        await self._connected().typing(peer)

    async def burn(self) -> None:
        self._connected().burn()
        self._peers.clear()
        self._publish(self.snapshot())

    def _connected(self) -> Client:
        if self._client is None:
            raise CableError("not connected")
        return self._client

    async def _forward(self, client: Client) -> None:
        try:
            async for event in client.events():
                self._publish(self._describe(event))
        except (CableError, OSError) as error:
            if self._client is client:
                self._client = None
                self._peers.clear()
                await client.close()
                self._publish({"type": "closed", "reason": str(error) or "connection lost"})
                self._publish(self.snapshot())

    def _describe(self, event: Event) -> dict:
        match event:
            case Secured(peer, fingerprint):
                previous = self._peers.get(peer)
                self._peers[peer] = fingerprint
                return {
                    "type": "secured",
                    "peer": peer,
                    "fingerprint": fingerprint,
                    "changed": previous is not None and previous != fingerprint,
                }
            case Message(peer, data):
                return {"type": "message", "peer": peer, "text": data.decode(errors="replace")}
            case Typing(peer):
                return {"type": "typing", "peer": peer}
            case Delivered(peer, message_id):
                return {"type": "delivered", "peer": peer, "id": message_id}
            case Unreachable(peer, reason):
                return {"type": "unreachable", "peer": peer, "reason": reason}
            case Rejected(peer, reason):
                return {"type": "rejected", "peer": peer, "reason": reason}

    def _publish(self, event: dict) -> None:
        for queue in list(self._listeners):
            if not queue.full():
                queue.put_nowait(event)
