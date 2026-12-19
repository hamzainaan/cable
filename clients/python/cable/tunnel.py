import hashlib
import struct

from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PrivateKey, MLDSA65PublicKey
from cryptography.hazmat.primitives.asymmetric.mlkem import MLKEM768PrivateKey, MLKEM768PublicKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .errors import TunnelError

OFFER = 0x01
ACCEPT = 0x02
DATA = 0x03

IDENTITY_SIZE = 1952
SHARE_SIZE = 32
KEM_KEY_SIZE = 1184
KEM_CIPHERTEXT_SIZE = 1088
SIGNATURE_SIZE = 3309
HEADER_SIZE = 9
TAG_SIZE = 16

OFFER_SIZE = 1 + IDENTITY_SIZE + SHARE_SIZE + KEM_KEY_SIZE + SIGNATURE_SIZE
ACCEPT_SIZE = 1 + IDENTITY_SIZE + SHARE_SIZE + KEM_CIPHERTEXT_SIZE + SIGNATURE_SIZE

OFFER_CONTEXT = b"cable/1 offer"
ACCEPT_CONTEXT = b"cable/1 accept"
KEYS_INFO = b"cable/1 keys"


def fingerprint(identity: bytes) -> str:
    digest = hashlib.sha256(identity).hexdigest()[:20].upper()
    return "-".join(digest[i : i + 4] for i in range(0, 20, 4))


def counter(data: bytes) -> int:
    return struct.unpack("!Q", data[1:HEADER_SIZE])[0]


def offer_share(offer: bytes) -> bytes:
    start = 1 + IDENTITY_SIZE
    return offer[start : start + SHARE_SIZE]


class Identity:
    def __init__(self, key: MLDSA65PrivateKey | None = None):
        self._key = key or MLDSA65PrivateKey.generate()
        self.public = self._key.public_key().public_bytes_raw()
        self.fingerprint = fingerprint(self.public)

    def sign(self, data: bytes, context: bytes) -> bytes:
        return self._key.sign(data, context)


class Session:
    def __init__(self, peer: bytes, send_key: bytes, receive_key: bytes):
        self.peer_fingerprint = fingerprint(peer)
        self._sealer = AESGCM(send_key)
        self._opener = AESGCM(receive_key)
        self._sent = 0
        self._expected = 0

    def seal(self, data: bytes) -> bytes:
        header = struct.pack("!BQ", DATA, self._sent)
        self._sent += 1
        return header + self._sealer.encrypt(_nonce(header), data, header)

    def open(self, payload: bytes) -> bytes:
        if len(payload) < HEADER_SIZE + TAG_SIZE or payload[0] != DATA:
            raise TunnelError("malformed data")
        header = payload[:HEADER_SIZE]
        number = counter(payload)
        if number < self._expected:
            raise TunnelError("replayed data")
        try:
            data = self._opener.decrypt(_nonce(header), payload[HEADER_SIZE:], header)
        except InvalidTag as error:
            raise TunnelError("data failed authentication") from error
        self._expected = number + 1
        return data


class Offer:
    def __init__(self, identity: Identity):
        self._share = X25519PrivateKey.generate()
        self._kem = MLKEM768PrivateKey.generate()
        body = (
            bytes([OFFER])
            + identity.public
            + self._share.public_key().public_bytes_raw()
            + self._kem.public_key().public_bytes_raw()
        )
        self.payload = body + identity.sign(body, OFFER_CONTEXT)

    @property
    def share(self) -> bytes:
        return offer_share(self.payload)

    def complete(self, accept: bytes) -> Session:
        peer, share, ciphertext, signature = _split(accept, ACCEPT, ACCEPT_SIZE)
        signed = hashlib.sha256(self.payload).digest() + accept[:-SIGNATURE_SIZE]
        _verify(peer, signature, signed, ACCEPT_CONTEXT)
        kem_secret = self._kem.decapsulate(ciphertext)
        dh_secret = _exchange(self._share, share)
        initiator, responder = _keys(kem_secret, dh_secret, self.payload, accept)
        return Session(peer, initiator, responder)


def answer(identity: Identity, offer: bytes) -> tuple[Session, bytes]:
    peer, share, kem_key, signature = _split(offer, OFFER, OFFER_SIZE)
    _verify(peer, signature, offer[:-SIGNATURE_SIZE], OFFER_CONTEXT)
    try:
        kem_secret, ciphertext = MLKEM768PublicKey.from_public_bytes(kem_key).encapsulate()
    except ValueError as error:
        raise TunnelError("bad key share") from error
    own = X25519PrivateKey.generate()
    dh_secret = _exchange(own, share)
    body = bytes([ACCEPT]) + identity.public + own.public_key().public_bytes_raw() + ciphertext
    accept = body + identity.sign(hashlib.sha256(offer).digest() + body, ACCEPT_CONTEXT)
    initiator, responder = _keys(kem_secret, dh_secret, offer, accept)
    return Session(peer, responder, initiator), accept


def _split(payload: bytes, kind: int, size: int) -> tuple[bytes, bytes, bytes, bytes]:
    if len(payload) != size or payload[0] != kind:
        raise TunnelError("malformed handshake")
    share_end = 1 + IDENTITY_SIZE + SHARE_SIZE
    return (
        payload[1 : 1 + IDENTITY_SIZE],
        payload[1 + IDENTITY_SIZE : share_end],
        payload[share_end:-SIGNATURE_SIZE],
        payload[-SIGNATURE_SIZE:],
    )


def _verify(identity: bytes, signature: bytes, data: bytes, context: bytes) -> None:
    try:
        MLDSA65PublicKey.from_public_bytes(identity).verify(signature, data, context)
    except (InvalidSignature, ValueError) as error:
        raise TunnelError("bad signature") from error


def _exchange(own: X25519PrivateKey, share: bytes) -> bytes:
    try:
        return own.exchange(X25519PublicKey.from_public_bytes(share))
    except ValueError as error:
        raise TunnelError("bad key share") from error


def _keys(kem_secret: bytes, dh_secret: bytes, offer: bytes, accept: bytes) -> tuple[bytes, bytes]:
    salt = hashlib.sha256(offer + accept).digest()
    hkdf = HKDF(algorithm=hashes.SHA256(), length=64, salt=salt, info=KEYS_INFO)
    keys = hkdf.derive(kem_secret + dh_secret)
    return keys[:32], keys[32:]


def _nonce(header: bytes) -> bytes:
    return bytes(4) + header[1:]
