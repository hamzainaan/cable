import asyncio
import contextlib
import ssl
import struct
from dataclasses import dataclass

from . import frames
from .errors import ProtocolError, RelayError
from .frames import Code, Kind

PORT = 14770


@dataclass(frozen=True)
class Delivery:
    sender: str
    payload: bytes


@dataclass(frozen=True)
class Failure:
    code: Code
    name: str


def secure_context(cafile: str | None = None) -> ssl.SSLContext:
    context = ssl.create_default_context(cafile=cafile)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    return context


class Relay:
    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        self._reader = reader
        self._writer = writer

    @classmethod
    async def connect(
        cls, host: str, name: str, port: int = PORT, context: ssl.SSLContext | None = None
    ) -> "Relay":
        reader, writer = await asyncio.open_connection(
            host, port, ssl=context or secure_context(), server_hostname=host
        )
        relay = cls(reader, writer)
        try:
            await relay._write(frames.hello(name))
            kind, body = await relay._read()
            if kind == Kind.ERROR:
                raise RelayError(_code(body), name)
            if kind != Kind.READY:
                raise ProtocolError("relay did not accept the hello")
        except BaseException:
            await relay.close()
            raise
        return relay

    async def send(self, to: str, payload: bytes) -> None:
        await self._write(frames.send(to, payload))

    async def ping(self) -> None:
        await self._write(frames.ping())

    async def receive(self) -> Delivery | Failure:
        while True:
            kind, body = await self._read()
            if kind == Kind.DELIVER:
                return Delivery(*frames.split_address(body))
            if kind == Kind.ERROR:
                code = _code(body)
                name = body[1:].decode("ascii", errors="replace")
                if code in frames.FATAL:
                    raise RelayError(code, name)
                return Failure(code, name)
            if kind != Kind.PONG:
                raise ProtocolError(f"unexpected frame {kind:#x}")

    async def close(self) -> None:
        self._writer.close()
        with contextlib.suppress(OSError, ssl.SSLError):
            await self._writer.wait_closed()

    async def _write(self, data: bytes) -> None:
        self._writer.write(data)
        await self._writer.drain()

    async def _read(self) -> tuple[int, bytes]:
        try:
            (size,) = struct.unpack("!I", await self._reader.readexactly(4))
            if not 1 <= size <= frames.FRAME_MAX:
                raise ProtocolError("frame size out of range")
            data = await self._reader.readexactly(size)
        except asyncio.IncompleteReadError as error:
            raise ConnectionError("relay closed the connection") from error
        return data[0], data[1:]


def _code(body: bytes) -> Code:
    try:
        return Code(body[0])
    except (IndexError, ValueError) as error:
        raise ProtocolError("relay sent an unknown error") from error
