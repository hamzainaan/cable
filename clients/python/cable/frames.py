import struct
from enum import IntEnum

from .errors import ProtocolError

VERSION = 1
NAME_MAX = 32
PAYLOAD_MAX = 65536
PING_MAX = 64
FRAME_MAX = 2 + NAME_MAX + PAYLOAD_MAX
NAME_ALPHABET = frozenset("abcdefghijklmnopqrstuvwxyz0123456789._-")


class Kind(IntEnum):
    HELLO = 0x01
    SEND = 0x02
    PING = 0x03
    READY = 0x81
    DELIVER = 0x82
    PONG = 0x83
    ERROR = 0x84


class Code(IntEnum):
    BAD_FRAME = 1
    BAD_VERSION = 2
    BAD_NAME = 3
    NAME_TAKEN = 4
    NOT_FOUND = 5
    BUSY = 6


FATAL = frozenset({Code.BAD_FRAME, Code.BAD_VERSION, Code.BAD_NAME, Code.NAME_TAKEN})


def valid_name(name: str) -> bool:
    return 0 < len(name) <= NAME_MAX and set(name) <= NAME_ALPHABET


def encode(kind: Kind, body: bytes = b"") -> bytes:
    return struct.pack("!IB", len(body) + 1, kind) + body


def checked(name: str) -> bytes:
    if not valid_name(name):
        raise ValueError(f"invalid name: {name!r}")
    return name.encode()


def address(name: str) -> bytes:
    raw = checked(name)
    return bytes([len(raw)]) + raw


def hello(name: str) -> bytes:
    return encode(Kind.HELLO, bytes([VERSION]) + checked(name))


def send(to: str, payload: bytes) -> bytes:
    if len(payload) > PAYLOAD_MAX:
        raise ValueError("payload is larger than 64 KiB")
    return encode(Kind.SEND, address(to) + payload)


def ping(data: bytes = b"") -> bytes:
    return encode(Kind.PING, data[:PING_MAX])


def split_address(body: bytes) -> tuple[str, bytes]:
    size = body[0] if body else 0
    name = body[1 : 1 + size].decode("ascii", errors="replace")
    if not valid_name(name):
        raise ProtocolError("relay sent an invalid name")
    return name, body[1 + size :]
