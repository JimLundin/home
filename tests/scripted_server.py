from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, HTTPServer
from queue import SimpleQueue
from threading import Thread
lazy from collections.abc import Generator, Sequence

from tests.local_github import Listening, Seen

UNSCRIPTED = '{"message":"unscripted"}'


@dataclass(frozen=True, slots=True)
class Exchange:
    method: str
    path: str
    reply: str
    auth: str
    needle: str = ""
    status: int = 200
    location: str = ""


def _handler(
    arrivals: SimpleQueue[Seen], exchanges: Sequence[Exchange]
) -> type[BaseHTTPRequestHandler]:
    pending = deque(exchanges)

    class Handler(BaseHTTPRequestHandler):
        def _matches(self, exchange: Exchange, body: str) -> bool:
            return (
                exchange.method == self.command
                and exchange.path == self.path
                and exchange.needle in body
                and self.headers.get("Authorization", "").startswith(
                    exchange.auth
                )
            )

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
            expected = next(iter(pending), None)
            found = (
                pending.popleft()
                if expected is not None and self._matches(expected, body)
                else Exchange(self.command, self.path, UNSCRIPTED, "", "", 404)
            )
            payload = found.reply.encode()
            self.send_response(found.status)
            self.send_header("Content-Type", "application/json")
            if found.location:
                self.send_header("Location", found.location)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            _ = self.wfile.write(payload)

        def do_GET(self) -> None:
            self._answer()

        def do_POST(self) -> None:
            self._answer()

    return Handler


@contextmanager
def serving(exchanges: Sequence[Exchange]) -> Generator[Listening]:
    arrivals: SimpleQueue[Seen] = SimpleQueue()
    server = HTTPServer(("127.0.0.1", 0), _handler(arrivals, exchanges))
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address[:2]
    try:
        yield Listening(f"http://{host}:{port}", arrivals)
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
