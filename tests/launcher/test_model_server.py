"""These talk to a real web server on this machine."""

from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from typing import ClassVar, override

import pytest

from toprope.launcher.model_server import is_answering


class Server(BaseHTTPRequestHandler):
    keys: ClassVar[list[str | None]] = []

    def do_GET(self) -> None:
        self.keys.append(self.headers["Authorization"])
        self.send_response(200 if self.path == "/v1/models" else 401)
        self.end_headers()

    @override
    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture
def address() -> Iterator[str]:
    Server.keys.clear()
    with HTTPServer(("127.0.0.1", 0), Server) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        yield f"http://127.0.0.1:{server.server_port}"
        server.shutdown()
        thread.join()


def test_running_server_answers(address: str) -> None:
    assert is_answering(f"{address}/v1/models", None)
    assert Server.keys == [None]


def test_api_key_is_sent(address: str) -> None:
    assert is_answering(f"{address}/v1/models", "sk-secret")
    assert Server.keys == ["Bearer sk-secret"]


def test_server_that_answers_with_an_error_is_still_running(address: str) -> None:
    assert is_answering(f"{address}/private", None)


def test_nothing_there_is_not_answering() -> None:
    with HTTPServer(("127.0.0.1", 0), Server) as server:
        unused_port = server.server_port

    assert not is_answering(f"http://127.0.0.1:{unused_port}/v1/models", None)
