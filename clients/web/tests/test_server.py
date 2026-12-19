import asyncio
import json
import os
import socket
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from bridge import Bridge
from cable import Client, Message, Secured, Typing, secure_context
from server import LocalServer

TOKEN = "secret-token"
RELAY = Path(os.environ.get("CABLE_RELAY", Path(__file__).parents[3] / "server" / "cable-relay"))


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class WebTest(unittest.IsolatedAsyncioTestCase):
    relay_port = 0
    context = None

    async def asyncSetUp(self):
        self.port = free_port()
        self.bridge = Bridge("localhost", self.relay_port, self.context)
        server = LocalServer(self.bridge, self.port, TOKEN)
        self.listener = await asyncio.start_server(server.handle, "127.0.0.1", self.port)
        self.origin = f"http://127.0.0.1:{self.port}"
        self.host = f"127.0.0.1:{self.port}"

    async def asyncTearDown(self):
        await self.bridge.disconnect()
        self.listener.close()
        self.listener.close_clients()
        await self.listener.wait_closed()

    async def request(self, method, path, headers=None, body=b""):
        reader, writer = await asyncio.open_connection("127.0.0.1", self.port)
        fields = {"Host": self.host, "Content-Length": str(len(body)), **(headers or {})}
        lines = [f"{method} {path} HTTP/1.1"] + [f"{k}: {v}" for k, v in fields.items()]
        writer.write(("\r\n".join(lines) + "\r\n\r\n").encode() + body)
        response = await reader.read()
        writer.close()
        head, _, payload = response.partition(b"\r\n\r\n")
        return int(head.split()[1]), head.decode(), payload

    async def post(self, action, data=None, headers=None):
        fields = {"Origin": self.origin, "X-Cable-Token": TOKEN, **(headers or {})}
        status, _, payload = await self.request(
            "POST", f"/api/{action}", fields, json.dumps(data or {}).encode()
        )
        return status, json.loads(payload)

    async def events(self):
        reader, writer = await asyncio.open_connection("127.0.0.1", self.port)
        request = f"GET /api/events?token={TOKEN} HTTP/1.1\r\nHost: {self.host}\r\n\r\n"
        writer.write(request.encode())
        await reader.readuntil(b"\r\n\r\n")
        self.addCleanup(writer.close)

        async def next_event():
            while True:
                line = await asyncio.wait_for(reader.readline(), timeout=5)
                if line.startswith(b"data: "):
                    return json.loads(line[6:])

        return next_event


class SecurityTest(WebTest):
    async def test_page_is_served_with_strict_headers(self):
        status, head, payload = await self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("Content-Security-Policy: default-src 'self'", head)
        self.assertIn(b"<title>cable</title>", payload)

    async def test_foreign_host_is_refused(self):
        status, _, _ = await self.request("GET", "/", {"Host": "evil.example:80"})
        self.assertEqual(status, 403)

    async def test_foreign_origin_is_refused(self):
        status, _ = await self.post("burn", headers={"Origin": "http://evil.example"})
        self.assertEqual(status, 403)

    async def test_wrong_token_is_refused(self):
        status, _ = await self.post("burn", headers={"X-Cable-Token": "guess"})
        self.assertEqual(status, 403)
        status, _, _ = await self.request("GET", "/api/events?token=guess")
        self.assertEqual(status, 403)

    async def test_unknown_path(self):
        status, _, _ = await self.request("GET", "/../server.py")
        self.assertEqual(status, 404)

    async def test_actions_need_a_connection(self):
        status, body = await self.post("send", {"peer": "bob", "text": "hi"})
        self.assertEqual((status, body["error"]), (400, "not connected"))

    async def test_events_start_with_state(self):
        next_event = await self.events()
        event = await next_event()
        self.assertEqual(event["type"], "state")
        self.assertIsNone(event["name"])


@unittest.skipUnless(RELAY.exists(), f"build the relay first: {RELAY}")
class FlowTest(WebTest):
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
        cls.relay_port = free_port()
        cls.process = subprocess.Popen(
            [str(RELAY), "-c", str(cert), "-k", str(key), "-p", str(cls.relay_port), "-i", "64"],
            stderr=subprocess.DEVNULL,
        )
        cls.context = secure_context(str(cert))
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            with socket.socket() as sock:
                if sock.connect_ex(("127.0.0.1", cls.relay_port)) == 0:
                    return
            time.sleep(0.05)
        raise RuntimeError("relay did not start")

    @classmethod
    def tearDownClass(cls):
        cls.process.terminate()
        cls.process.wait(timeout=5)
        cls.workdir.cleanup()

    async def test_browser_user_talks_to_a_python_client(self):
        next_event = await self.events()
        await next_event()
        status, _ = await self.post(
            "connect", {"host": "localhost", "port": self.relay_port, "name": "web"}
        )
        self.assertEqual(status, 200)
        state = await next_event()
        self.assertEqual(state["name"], "web")

        bob = await Client.connect("localhost", "bob", self.relay_port, context=self.context)
        self.addAsyncCleanup(bob.close)
        bob_events = bob.events()

        self.assertEqual((await self.post("open", {"peer": "bob"}))[0], 200)
        self.assertEqual(await anext(bob_events), Secured("web", state["fingerprint"]))
        secured = await next_event()
        self.assertEqual(
            (secured["type"], secured["peer"], secured["fingerprint"]),
            ("secured", "bob", bob.fingerprint),
        )

        _, sent = await self.post("send", {"peer": "bob", "text": "merhaba 👋"})
        self.assertEqual(await anext(bob_events), Message("web", "merhaba 👋".encode()))
        self.assertEqual(await next_event(), {"type": "delivered", "peer": "bob", "id": sent["id"]})
        await self.post("typing", {"peer": "bob"})
        self.assertEqual(await anext(bob_events), Typing("web"))
        await bob.typing("web")
        self.assertEqual(await next_event(), {"type": "typing", "peer": "bob"})
        await bob.send("web", b"<b>hi</b>")
        self.assertEqual(
            await next_event(), {"type": "message", "peer": "bob", "text": "<b>hi</b>"}
        )

        self.assertEqual((await self.post("burn"))[0], 200)
        self.assertEqual((await next_event())["peers"], {})


if __name__ == "__main__":
    unittest.main()
