import asyncio
import contextlib
import ssl
import struct
from collections.abc import AsyncIterator
from dataclasses import dataclass

from .errors import TunnelError
from .frames import Code
from .relay import PORT, Delivery, Failure, Relay
from .tunnel import ACCEPT, DATA, OFFER, Identity, Offer, Session, answer, counter, offer_share

KEEPALIVE = 30
MESSAGE = 0x01
TYPING = 0x02
RECEIVED = 0x03


@dataclass(frozen=True)
class Secured:
    peer: str
    fingerprint: str


@dataclass(frozen=True)
class Message:
    peer: str
    data: bytes


@dataclass(frozen=True)
class Typing:
    peer: str


@dataclass(frozen=True)
class Delivered:
    peer: str
    id: int


@dataclass(frozen=True)
class Unreachable:
    peer: str
    reason: str


@dataclass(frozen=True)
class Rejected:
    peer: str
    reason: str


Event = Secured | Message | Typing | Delivered | Unreachable | Rejected


class Client:
    def __init__(self, relay: Relay, name: str, identity: Identity):
        self.name = name
        self.identity = identity
        self._relay = relay
        self._offers: dict[str, Offer] = {}
        self._sessions: dict[str, Session] = {}
        self._keepalive = asyncio.create_task(self._ping())

    @classmethod
    async def connect(
        cls,
        host: str,
        name: str,
        port: int = PORT,
        identity: Identity | None = None,
        context: ssl.SSLContext | None = None,
    ) -> "Client":
        relay = await Relay.connect(host, name, port, context)
        return cls(relay, name, identity or Identity())

    @property
    def fingerprint(self) -> str:
        return self.identity.fingerprint

    def secured(self, peer: str) -> bool:
        return peer in self._sessions

    async def open(self, peer: str) -> None:
        if peer == self.name:
            raise ValueError("cannot open a tunnel to yourself")
        offer = Offer(self.identity)
        self._offers[peer] = offer
        await self._relay.send(peer, offer.payload)

    async def send(self, peer: str, data: bytes) -> int:
        return await self._seal(peer, bytes([MESSAGE]) + data)

    async def typing(self, peer: str) -> None:
        await self._seal(peer, bytes([TYPING]))

    def burn(self, peer: str | None = None) -> None:
        if peer is None:
            self._offers.clear()
            self._sessions.clear()
            return
        self._offers.pop(peer, None)
        self._sessions.pop(peer, None)

    async def events(self) -> AsyncIterator[Event]:
        while True:
            received = await self._relay.receive()
            if isinstance(received, Failure):
                event = self._on_failure(received)
            else:
                event = await self._on_delivery(received)
            if event is not None:
                yield event

    async def close(self) -> None:
        self._keepalive.cancel()
        self.burn()
        await self._relay.close()

    async def __aenter__(self) -> "Client":
        return self

    async def __aexit__(self, *_) -> None:
        await self.close()

    def _on_failure(self, failure: Failure) -> Event:
        if failure.code == Code.BUSY:
            return Unreachable(failure.name, "busy")
        self.burn(failure.name)
        return Unreachable(failure.name, "offline")

    async def _on_delivery(self, delivery: Delivery) -> Event | None:
        peer, payload = delivery.sender, delivery.payload
        kind = payload[0] if payload else None
        try:
            if kind == OFFER:
                return await self._on_offer(peer, payload)
            if kind == ACCEPT:
                return self._on_accept(peer, payload)
            if kind == DATA:
                return await self._on_data(peer, payload)
        except TunnelError as error:
            return Rejected(peer, str(error))
        return Rejected(peer, "unknown payload")

    async def _on_offer(self, peer: str, payload: bytes) -> Event | None:
        pending = self._offers.get(peer)
        if pending is not None and pending.share < offer_share(payload):
            return None
        session, accept = answer(self.identity, payload)
        self._offers.pop(peer, None)
        self._sessions[peer] = session
        await self._relay.send(peer, accept)
        return Secured(peer, session.peer_fingerprint)

    def _on_accept(self, peer: str, payload: bytes) -> Event | None:
        offer = self._offers.pop(peer, None)
        if offer is None:
            return None
        session = offer.complete(payload)
        self._sessions[peer] = session
        return Secured(peer, session.peer_fingerprint)

    async def _on_data(self, peer: str, payload: bytes) -> Event:
        session = self._sessions.get(peer)
        if session is None:
            raise TunnelError("no tunnel")
        content = session.open(payload)
        kind, body = content[:1], content[1:]
        if kind == bytes([MESSAGE]):
            await self._seal(peer, bytes([RECEIVED]) + struct.pack("!Q", counter(payload)))
            return Message(peer, body)
        if kind == bytes([TYPING]) and not body:
            return Typing(peer)
        if kind == bytes([RECEIVED]) and len(body) == 8:
            return Delivered(peer, struct.unpack("!Q", body)[0])
        raise TunnelError("unknown content")

    async def _seal(self, peer: str, content: bytes) -> int:
        session = self._sessions.get(peer)
        if session is None:
            raise TunnelError(f"no tunnel to {peer}")
        data = session.seal(content)
        await self._relay.send(peer, data)
        return counter(data)

    async def _ping(self) -> None:
        with contextlib.suppress(OSError, ssl.SSLError):
            while True:
                await asyncio.sleep(KEEPALIVE)
                await self._relay.ping()
