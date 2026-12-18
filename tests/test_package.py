import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.metadata import version
from pathlib import Path
from typing import Annotated

import yily

_VALID_ENV_ID = "ENV0123456789ab"
_VALID_TOKEN = "yily_" + "a" * 32


@contextmanager
def _mock_yily_server() -> Iterator[str]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            return

        def do_GET(self) -> None:
            if self.path == f"/api/v1/environments/{_VALID_ENV_ID}/variables":
                payload = {
                    "status": "success",
                    "message": "ok",
                    "data": [
                        {"name": "DB_HOST"},
                        {"name": "DB_PORT"},
                        {"name": "RATE"},
                        {"name": "DEBUG"},
                        {"name": "TIMEOUT"},
                        {"name": "SECRET"},
                    ],
                }
                body = json.dumps(payload).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(404)
            self.end_headers()

        def do_POST(self) -> None:
            if self.path != f"/api/v1/environments/{_VALID_ENV_ID}/variables/values":
                self.send_response(404)
                self.end_headers()
                return

            length = int(self.headers.get("Content-Length", "0"))
            req_body = json.loads(self.rfile.read(length).decode("utf-8"))
            values = {
                ("DB_HOST", 0): "db.internal",
                ("DB_PORT", 0): "5432",
                ("RATE", 0): "0.75",
                ("DEBUG", 0): "true",
                ("TIMEOUT", 0): "2m30s",
                ("SECRET", 0): "active-secret",
                ("SECRET", 1): "legacy-secret",
            }
            data: dict[str, str] = {}
            for item in req_body["variables"]:
                key = (item["name"], item.get("version", 0))
                if key in values:
                    data[item["name"]] = values[key]

            body = json.dumps({"status": "success", "data": data}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address[:2]
        assert isinstance(host, str)
        yield f"http://{host}:{port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2.0)


def test_package_exposes_version() -> None:
    assert isinstance(yily.__version__, str)
    assert yily.__version__ == version("yily")


def test_public_exports() -> None:
    expected = {
        "APIError",
        "Client",
        "Config",
        "Transport",
        "TransportRequest",
        "TransportResponse",
        "Var",
        "YilyError",
        "YilyErrorCode",
        "__version__",
    }
    assert set(yily.__all__) == expected
    for name in expected:
        assert hasattr(yily, name)


def test_py_typed_marker_is_present() -> None:
    assert yily.__file__ is not None
    assert (Path(yily.__file__).parent / "py.typed").is_file()


def test_end_to_end_public_api() -> None:
    @dataclass(frozen=True)
    class AppConfig:
        db_host: Annotated[str, yily.Var("db host")]
        db_port: Annotated[int, yily.Var("DB_PORT")]
        rate: Annotated[float, yily.Var("RATE")]
        debug: Annotated[bool, yily.Var("DEBUG")]
        timeout: Annotated[timedelta, yily.Var("TIMEOUT")]
        legacy_secret: Annotated[str, yily.Var("SECRET", version=1)]
        service: str = "billing"

    with _mock_yily_server() as base_url:
        client = yily.Client(
            yily.Config(
                base_url=base_url,
                environment_id=_VALID_ENV_ID,
                token=_VALID_TOKEN,
            )
        )

        assert client.get("DB_HOST") == "db.internal"
        assert client.get_version("SECRET", 1) == "legacy-secret"
        assert client.get_all() == {
            "DB_HOST": "db.internal",
            "DB_PORT": "5432",
            "RATE": "0.75",
            "DEBUG": "true",
            "TIMEOUT": "2m30s",
            "SECRET": "active-secret",
        }

        loaded = client.load(AppConfig)
        assert loaded == AppConfig(
            db_host="db.internal",
            db_port=5432,
            rate=0.75,
            debug=True,
            timeout=timedelta(minutes=2, seconds=30),
            legacy_secret="legacy-secret",
            service="billing",
        )
