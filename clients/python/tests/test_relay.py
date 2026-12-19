import asyncio
import os
import socket
import ssl
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from cable import (
    Client,
    Delivered,
    Message,
    RelayError,
    Secured,
    Typing,
    Unreachable,
    secure_context,
)
from cable.frames import Code, encode, hello
from cable.relay import Relay

RELAY = Path(os.environ.get("CABLE_RELAY", Path(__file__).parents[3] / "server" / "cable-relay"))


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@unittest.skipUnless(RELAY.exists(), f"build the relay first: {RELAY}")
class RelayTest(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.workdir = tempfile.TemporaryDirectory()
        cert = Path(cls.workdir.name, "cert.pem")
        key = Path(cls.workdir.name, "key.pem")
        subprocess.run(
            ["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256"]
            + ["-nodes", "-days", "1", "-subj", "/CN=localhost"]
            + ["-addext", "subjectAltName=DNS:localhost"]
            + ["-keyout", str(key), "-out", str(cert)],
            check=True,
            capture_output=True,
        )
        cls.port = free_port()
        cls.process = subprocess.Popen(
            [str(RELAY), "-c", str(cert), "-k", str(key), "-p", str(cls.port), "-i", "64"],
            stderr=subprocess.DEVNULL,
        )
        cls.context = secure_context(str(cert))
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            with socket.socket() as sock:
                if sock.connect_ex(("127.0.0.1", cls.port)) == 0:
                    return
            time.sleep(0.05)
        raise RuntimeError("relay did not start")

    @classmethod
    def tearDownClass(cls):
        cls.process.terminate()
        cls.process.wait(timeout=5)
        cls.workdir.cleanup()

    async def connect(self, name: str) -> Client:
        client = await Client.connect("localhost", name, self.port, context=self.context)
        self.addAsyncCleanup(client.close)
        return client

    async def next_event(self, client: Client, events: dict):
        if client not in events:
            events[client] = client.events()
        return await asyncio.wait_for(anext(events[client]), timeout=5)

    async def test_two_clients_talk(self):
        alice, bob = await self.connect("alice"), await self.connect("bob")
        events = {}
        await alice.open("bob")
        self.assertEqual(await self.next_event(bob, events), Secured("alice", alice.fingerprint))
        self.assertEqual(await self.next_event(alice, events), Secured("bob", bob.fingerprint))

        sent = await alice.send("bob", b"hello bob")
        self.assertEqual(await self.next_event(bob, events), Message("alice", b"hello bob"))
        self.assertEqual(await self.next_event(alice, events), Delivered("bob", sent))
        await bob.typing("alice")
        self.assertEqual(await self.next_event(alice, events), Typing("bob"))
        await bob.send("alice", b"hello alice")
        self.assertEqual(await self.next_event(alice, events), Message("bob", b"hello alice"))

    async def test_offers_cross(self):
        alice, bob = await self.connect("carol"), await self.connect("dave")
        events = {}
        await asyncio.gather(alice.open("dave"), bob.open("carol"))
        secured = await asyncio.gather(self.next_event(alice, events), self.next_event(bob, events))
        expected = [Secured("dave", bob.fingerprint), Secured("carol", alice.fingerprint)]
        self.assertEqual(secured, expected)
        sent = await alice.send("dave", b"crossed")
        self.assertEqual(await self.next_event(bob, events), Message("carol", b"crossed"))
        self.assertEqual(await self.next_event(alice, events), Delivered("dave", sent))
        await bob.send("carol", b"fine")
        self.assertEqual(await self.next_event(alice, events), Message("dave", b"fine"))

    async def test_offline_peer(self):
        erin = await self.connect("erin")
        await erin.open("nobody")
        self.assertEqual(await self.next_event(erin, {}), Unreachable("nobody", "offline"))

    async def test_slow_reader_makes_sender_busy(self):
        reader = await Relay.connect("localhost", "ivan", self.port, self.context)
        self.addAsyncCleanup(reader.close)
        sender = await Relay.connect("localhost", "judy", self.port, self.context)
        self.addAsyncCleanup(sender.close)
        for _ in range(400):
            await sender.send("ivan", bytes(65536))
        failure = await asyncio.wait_for(sender.receive(), timeout=5)
        self.assertEqual((failure.code, failure.name), (Code.BUSY, "ivan"))

    async def test_name_taken(self):
        await self.connect("frank")
        with self.assertRaises(RelayError) as caught:
            await Relay.connect("localhost", "frank", self.port, self.context)
        self.assertEqual(caught.exception.code, Code.NAME_TAKEN)

    async def test_bad_version(self):
        reader, writer = await self.raw()
        writer.write(encode(1, b"\x09grace"))
        self.assertEqual(await reader.read(), b"\x00\x00\x00\x02\x84\x02")

    async def test_send_before_hello(self):
        reader, writer = await self.raw()
        writer.write(encode(2, b"\x03bob"))
        self.assertEqual(await reader.read(), b"\x00\x00\x00\x02\x84\x01")

    async def test_oversized_frame(self):
        reader, writer = await self.raw()
        writer.write(hello("heidi") + b"\x7f\xff\xff\xff")
        self.assertEqual(await reader.read(), b"\x00\x00\x00\x01\x81\x00\x00\x00\x02\x84\x01")

    async def test_ping(self):
        reader, writer = await self.raw()
        writer.write(encode(3, b"abc"))
        self.assertEqual(await reader.readexactly(8), b"\x00\x00\x00\x04\x83abc")

    async def test_old_tls_is_refused(self):
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        context.maximum_version = ssl.TLSVersion.TLSv1_2
        with self.assertRaises((ssl.SSLError, ConnectionError)):
            await asyncio.open_connection("localhost", self.port, ssl=context)

    async def raw(self):
        reader, writer = await asyncio.open_connection(
            "localhost", self.port, ssl=self.context, server_hostname="localhost"
        )
        self.addCleanup(writer.close)
        return reader, writer


if __name__ == "__main__":
    unittest.main()
