import argparse
import asyncio
import contextlib
import json
import os
import secrets
import webbrowser
from dataclasses import dataclass
from http import HTTPStatus
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from bridge import Bridge
from cable import PORT, CableError, secure_context

STATIC = Path(__file__).parent / "static"
FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/logo.png": ("logo.png", "image/png"),
    "/mark.png": ("mark.png", "image/png"),
    "/favicon.png": ("favicon.png", "image/png"),
}
SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}
BODY_LIMIT = 70_000
HEADER_LIMIT = 64
HEARTBEAT = 15
LOCAL_PORT = 8470


class HttpError(Exception):
    def __init__(self, status: HTTPStatus, message: str = ""):
        super().__init__(message or status.phrase)
        self.status = status


@dataclass(frozen=True)
class Request:
    method: str
    path: str
    query: dict[str, str]
    headers: dict[str, str]
    body: bytes


async def read_request(reader: asyncio.StreamReader) -> Request:
    parts = (await reader.readline()).decode("latin-1").split()
    if len(parts) != 3:
        raise HttpError(HTTPStatus.BAD_REQUEST)
    method, target, _ = parts
    headers = {}
    while (line := await reader.readline()) not in (b"\r\n", b"\n", b""):
        name, _, value = line.decode("latin-1").partition(":")
        headers[name.strip().lower()] = value.strip()
        if len(headers) > HEADER_LIMIT:
            raise HttpError(HTTPStatus.BAD_REQUEST)
    length = headers.get("content-length", "0")
    if not length.isdigit():
        raise HttpError(HTTPStatus.BAD_REQUEST)
    if int(length) > BODY_LIMIT:
        raise HttpError(HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
    body = await reader.readexactly(int(length))
    url = urlsplit(target)
    return Request(method, url.path, dict(parse_qsl(url.query)), headers, body)


def head(status: HTTPStatus, headers: dict[str, str]) -> bytes:
    fields = {**SECURITY_HEADERS, **headers, "Connection": "close"}
    lines = [f"HTTP/1.1 {status.value} {status.phrase}"]
    lines += [f"{name}: {value}" for name, value in fields.items()]
    return ("\r\n".join(lines) + "\r\n\r\n").encode()


async def respond(
    writer: asyncio.StreamWriter, status: HTTPStatus, body: bytes, content_type: str
) -> None:
    headers = {"Content-Type": content_type, "Content-Length": str(len(body))}
    writer.write(head(status, headers) + body)
    await writer.drain()


async def respond_json(writer: asyncio.StreamWriter, status: HTTPStatus, data: dict) -> None:
    await respond(writer, status, json.dumps(data).encode(), "application/json")


class LocalServer:
    def __init__(self, bridge: Bridge, port: int, token: str):
        self.bridge = bridge
        self.token = token.encode()
        self.hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        self.origins = {f"http://{host}" for host in self.hosts}
        self.actions = {
            "/api/connect": lambda data: bridge.connect(data["host"], data["port"], data["name"]),
            "/api/open": lambda data: bridge.open(data["peer"]),
            "/api/send": lambda data: bridge.send(data["peer"], data["text"]),
            "/api/typing": lambda data: bridge.typing(data["peer"]),
            "/api/burn": lambda data: bridge.burn(),
            "/api/disconnect": lambda data: bridge.disconnect(),
        }

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            await self._route(await read_request(reader), writer)
        except HttpError as error:
            await respond_json(writer, error.status, {"error": str(error)})
        except (ConnectionError, asyncio.IncompleteReadError):
            pass
        finally:
            writer.close()

    async def _route(self, request: Request, writer: asyncio.StreamWriter) -> None:
        if request.headers.get("host") not in self.hosts:
            raise HttpError(HTTPStatus.FORBIDDEN, "unknown host")
        if request.method == "GET" and request.path in FILES:
            name, content_type = FILES[request.path]
            await respond(writer, HTTPStatus.OK, (STATIC / name).read_bytes(), content_type)
        elif request.method == "GET" and request.path == "/api/events":
            self._authorize(request.query.get("token", ""))
            await self._stream(writer)
        elif request.method == "POST" and request.path in self.actions:
            if request.headers.get("origin") not in self.origins:
                raise HttpError(HTTPStatus.FORBIDDEN, "unknown origin")
            self._authorize(request.headers.get("x-cable-token", ""))
            await self._act(request, writer)
        else:
            raise HttpError(HTTPStatus.NOT_FOUND)

    def _authorize(self, token: str) -> None:
        if not secrets.compare_digest(token.encode(), self.token):
            raise HttpError(HTTPStatus.FORBIDDEN, "bad token")

    async def _act(self, request: Request, writer: asyncio.StreamWriter) -> None:
        try:
            data = json.loads(request.body or b"{}")
            result = await self.actions[request.path](data)
        except (CableError, OSError, ValueError, KeyError, TypeError) as error:
            raise HttpError(HTTPStatus.BAD_REQUEST, str(error) or type(error).__name__) from error
        await respond_json(writer, HTTPStatus.OK, {"ok": True, **(result or {})})

    async def _stream(self, writer: asyncio.StreamWriter) -> None:
        writer.write(head(HTTPStatus.OK, {"Content-Type": "text/event-stream"}))
        queue = self.bridge.subscribe()
        try:
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), HEARTBEAT)
                    chunk = f"data: {json.dumps(event)}\n\n"
                except TimeoutError:
                    chunk = ": ping\n\n"
                writer.write(chunk.encode())
                await writer.drain()
        finally:
            self.bridge.unsubscribe(queue)


async def serve(args: argparse.Namespace) -> None:
    token = secrets.token_urlsafe(32)
    context = secure_context(args.cafile) if args.cafile else None
    server = LocalServer(Bridge(args.relay, args.relay_port, context), args.port, token)
    listener = await asyncio.start_server(server.handle, "127.0.0.1", args.port)
    url = f"http://127.0.0.1:{args.port}/#{token}"
    print(f"cable web client is running. Open this link:\n\n  {url}\n", flush=True)
    print("Press Ctrl-C to stop.", flush=True)
    if not args.no_browser:
        webbrowser.open(url)
    async with listener:
        await listener.serve_forever()


def main() -> None:
    parser = argparse.ArgumentParser(description="Use cable from your browser.")
    parser.add_argument("relay", nargs="?", default=os.environ.get("CABLE_RELAY", ""))
    parser.add_argument("--relay-port", type=int, default=PORT)
    parser.add_argument("--port", type=int, default=LOCAL_PORT, help="local port for the page")
    parser.add_argument("--cafile", help="trust this certificate file, for testing")
    parser.add_argument("--no-browser", action="store_true", help="do not open a browser")
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(serve(parser.parse_args()))


if __name__ == "__main__":
    main()
