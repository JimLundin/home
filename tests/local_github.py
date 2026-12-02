from contextlib import contextmanager
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, HTTPServer
from queue import SimpleQueue
from threading import Thread
lazy from collections.abc import Generator, Mapping

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from ordered import FrozenList

MINTED = '{"token":"installed","expires_at":"2099-01-01T00:00:00Z"}'


@dataclass(frozen=True, slots=True)
class Seen:
    method: str
    path: str
    headers: Mapping[str, str]
    body: str


@dataclass(frozen=True, slots=True)
class Listening:
    endpoint: str
    arrivals: SimpleQueue[Seen]


def rsa_pem() -> str:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.TraditionalOpenSSL,
        serialization.NoEncryption(),
    ).decode()


def _handler(
    arrivals: SimpleQueue[Seen], status: int, reply: str
) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def _answer(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length).decode()
            arrivals.put(
                Seen(
                    self.command,
                    self.path,
                    {
                        name.lower(): value
                        for name, value in self.headers.items()
                    },
                    body,
                )
            )
            minting = self.path.endswith("/access_tokens")
            payload = (MINTED if minting else reply).encode()
            self.send_response(201 if minting else status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            _ = self.wfile.write(payload)

        def do_GET(self) -> None:
            self._answer()

        def do_POST(self) -> None:
            self._answer()

    return Handler


@contextmanager
def listening(
    status: int = 200, reply: str = '{"ok":true}'
) -> Generator[Listening]:
    arrivals: SimpleQueue[Seen] = SimpleQueue()
    server = HTTPServer(("127.0.0.1", 0), _handler(arrivals, status, reply))
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address[:2]
    try:
        yield Listening(f"http://{host}:{port}", arrivals)
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def received(server: Listening) -> FrozenList[Seen]:
    found: list[Seen] = []
    while not server.arrivals.empty():
        found.append(server.arrivals.get_nowait())
    return FrozenList(found)
