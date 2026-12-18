"""Unit and HTTP integration tests for Client."""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

import yily
from yily import (
    APIError,
    Client,
    Config,
    TransportRequest,
    TransportResponse,
    YilyError,
    YilyErrorCode,
)

VALID_BASE_URL = "https://yily.example.com"
VALID_ENV_ID = "ENV0123456789Ab"
VALID_TOKEN = "yily_" + "aB09_-" * 5 + "xy"


class _FakeTransport:
    def __init__(self, responses: list[TransportResponse]) -> None:
        self._responses = list(responses)
        self.requests: list[TransportRequest] = []

    def send(self, request: TransportRequest) -> TransportResponse:
        self.requests.append(request)
        return self._responses.pop(0)


def _json_response(status: int, payload: object) -> TransportResponse:
    return TransportResponse(
        status_code=status,
        headers={"content-type": ("application/json",)},
        body=json.dumps(payload).encode("utf-8"),
    )


def _make_config(
    transport: _FakeTransport,
    *,
    base_url: str = VALID_BASE_URL,
    allow_insecure_http: bool = False,
) -> Config:
    return Config(
        base_url=base_url,
        environment_id=VALID_ENV_ID,
        token=VALID_TOKEN,
        allow_insecure_http=allow_insecure_http,
        transport=transport,
    )


def test_public_client_export() -> None:
    assert yily.Client is Client
    assert "Client" in yily.__all__


class TestClientInit:
    def test_rejects_non_config_with_type_error(self) -> None:
        with pytest.raises(TypeError):
            Client({"base_url": VALID_BASE_URL})  # type: ignore[arg-type]

    def test_repr_and_str_never_expose_token(self) -> None:
        cfg = Config(
            base_url=VALID_BASE_URL,
            environment_id=VALID_ENV_ID,
            token=VALID_TOKEN,
        )
        client = Client(cfg)
        assert VALID_TOKEN not in repr(client)
        assert VALID_TOKEN not in str(client)
        assert VALID_BASE_URL in repr(client)
        assert VALID_ENV_ID in repr(client)


class TestClientGet:
    def test_get_normalizes_name_and_sends_batch_post(self) -> None:
        transport = _FakeTransport(
            [_json_response(200, {"status": 200, "data": {"DB_HOST": "localhost"}})]
        )
        client = Client(
            _make_config(transport, base_url="https://yily.example.com/sub/")
        )

        assert client.get(" db  host ") == "localhost"

        assert len(transport.requests) == 1
        req = transport.requests[0]
        assert req.method == "POST"
        assert (
            req.url
            == f"https://yily.example.com/sub/api/v1/environments/{VALID_ENV_ID}/variables/values"
        )
        assert req.headers["Authorization"] == f"Bearer {VALID_TOKEN}"
        assert req.headers["Accept"] == "application/json"
        assert req.headers["Content-Type"] == "application/json"
        assert req.body is not None
        assert json.loads(req.body.decode("utf-8")) == {
            "variables": [{"name": "DB_HOST"}]
        }

    def test_get_accepts_empty_string_value(self) -> None:
        transport = _FakeTransport(
            [_json_response(200, {"status": 200, "data": {"EMPTY_VAR": ""}})]
        )
        client = Client(_make_config(transport))
        assert client.get("EMPTY_VAR") == ""

    @pytest.mark.parametrize(
        "payload",
        [
            {"status": 200, "data": {}},
            {"status": 200, "data": None},
            {"status": 200},
        ],
    )
    def test_get_missing_variable_raises_variable_not_found(
        self,
        payload: dict[str, object],
    ) -> None:
        transport = _FakeTransport([_json_response(200, payload)])
        client = Client(_make_config(transport))

        with pytest.raises(YilyError) as exc_info:
            client.get("MISSING_VAR")
        assert exc_info.value.code is YilyErrorCode.VARIABLE_NOT_FOUND

    def test_get_invalid_variable_name_rejected_before_transport(self) -> None:
        transport = _FakeTransport([])
        client = Client(_make_config(transport))

        with pytest.raises(YilyError) as exc_info:
            client.get("BAD-NAME")
        assert exc_info.value.code is YilyErrorCode.INVALID_VARIABLE_NAME
        assert transport.requests == []

    def test_get_forwards_cancel_event(self) -> None:
        transport = _FakeTransport(
            [_json_response(200, {"status": 200, "data": {"DB_HOST": "localhost"}})]
        )
        client = Client(_make_config(transport))
        active_cancel = threading.Event()

        assert client.get("DB_HOST", cancel=active_cancel) == "localhost"
        assert transport.requests[0].cancel is active_cancel

        pre_cancelled = threading.Event()
        pre_cancelled.set()
        with pytest.raises(YilyError) as exc_info:
            client.get("DB_HOST", cancel=pre_cancelled)
        assert exc_info.value.code is YilyErrorCode.REQUEST_FAILED
        assert len(transport.requests) == 1

    def test_get_forwards_allow_insecure_http_flag(self) -> None:
        transport = _FakeTransport(
            [_json_response(200, {"status": 200, "data": {"DB_HOST": "localhost"}})]
        )
        client = Client(
            _make_config(
                transport,
                base_url="http://yily.internal:8080",
                allow_insecure_http=True,
            )
        )
        assert client.get("DB_HOST") == "localhost"
        assert transport.requests[0].allow_insecure_http is True


class TestClientGetVersion:
    @pytest.mark.parametrize("version", [1, 100, (1 << 63) - 1])
    def test_get_version_sends_version_in_batch_body(self, version: int) -> None:
        transport = _FakeTransport(
            [_json_response(200, {"status": 200, "data": {"API_KEY": "v-val"}})]
        )
        client = Client(_make_config(transport))

        assert client.get_version("api_key", version) == "v-val"

        req = transport.requests[0]
        assert req.body is not None
        assert json.loads(req.body.decode("utf-8")) == {
            "variables": [{"name": "API_KEY", "version": version}]
        }

    @pytest.mark.parametrize(
        "bad_version",
        [0, -1, -100, True, False, 1.0, "2", None, 1 << 63, 10**400],
    )
    def test_invalid_version_rejected_before_transport(
        self,
        bad_version: object,
    ) -> None:
        transport = _FakeTransport([])
        client = Client(_make_config(transport))

        with pytest.raises(YilyError) as exc_info:
            client.get_version("API_KEY", bad_version)  # type: ignore[arg-type]
        assert exc_info.value.code is YilyErrorCode.INVALID_VERSION
        assert transport.requests == []

    def test_missing_version_surfaces_404_api_error_distinct_from_variable_not_found(
        self,
    ) -> None:
        transport = _FakeTransport(
            [
                _json_response(
                    404,
                    {
                        "status": 404,
                        "code": "VARIABLE_VERSION_NOT_FOUND",
                        "message": "version 9 not found",
                    },
                )
            ]
        )
        client = Client(_make_config(transport))

        with pytest.raises(APIError) as exc_info:
            client.get_version("API_KEY", 9)
        assert exc_info.value.code is YilyErrorCode.NOT_FOUND
        assert exc_info.value.status_code == 404
        assert exc_info.value.api_code == "VARIABLE_VERSION_NOT_FOUND"


class TestResponseAndErrorHandling:
    @pytest.mark.parametrize(
        ("status", "body", "expected_code", "expected_api_code"),
        [
            (
                401,
                b'{"code":"INVALID_PAT","message":"unauthorized"}',
                YilyErrorCode.UNAUTHORIZED,
                "INVALID_PAT",
            ),
            (401, b"", YilyErrorCode.UNAUTHORIZED, None),
            (404, b"<html>Not Found</html>", YilyErrorCode.NOT_FOUND, None),
            (
                400,
                b'{"message":"bad request"}',
                YilyErrorCode.API_ERROR,
                None,
            ),
            (
                500,
                b'{"code":123,"message":["invalid"]}',
                YilyErrorCode.API_ERROR,
                None,
            ),
            (302, b"redirect body secret", YilyErrorCode.API_ERROR, None),
        ],
    )
    def test_non_2xx_always_produces_api_error_without_raw_body_leak(
        self,
        status: int,
        body: bytes,
        expected_code: YilyErrorCode,
        expected_api_code: str | None,
    ) -> None:
        transport = _FakeTransport([TransportResponse(status, {}, body)])
        client = Client(_make_config(transport))

        with pytest.raises(APIError) as exc_info:
            client.get("DB_HOST")
        assert exc_info.value.code is expected_code
        assert exc_info.value.status_code == status
        assert exc_info.value.api_code == expected_api_code
        assert "<html>" not in exc_info.value.message
        assert "redirect body secret" not in exc_info.value.message

    def test_api_error_with_code_only_has_no_trailing_colon(self) -> None:
        transport = _FakeTransport(
            [TransportResponse(429, {}, b'{"code": "RATE_LIMITED"}')]
        )
        client = Client(_make_config(transport))

        with pytest.raises(APIError) as exc_info:
            client.get("DB_HOST")
        assert exc_info.value.code is YilyErrorCode.API_ERROR
        assert exc_info.value.status_code == 429
        assert exc_info.value.api_code == "RATE_LIMITED"
        assert exc_info.value.message == (
            "yily: api error (status 429, code RATE_LIMITED)"
        )

    @pytest.mark.parametrize(
        "bad_body",
        [
            b"",
            b"\xff\xfe",
            b"not-json secret_value_123",
            b"[]",
            b'"just a string"',
            b'{"status": 200, "data": []}',
            b'{"status": 200, "data": {"PORT": 5432}}',
            b'{"status": 200, "data": {"K": null}}',
        ],
    )
    def test_malformed_2xx_produces_decode_failed_without_body_leak(
        self,
        bad_body: bytes,
    ) -> None:
        transport = _FakeTransport([TransportResponse(200, {}, bad_body)])
        client = Client(_make_config(transport))

        with pytest.raises(YilyError) as exc_info:
            client.get("DB_HOST")
        assert exc_info.value.code is YilyErrorCode.DECODE_FAILED
        assert "secret_value_123" not in exc_info.value.message

    def test_batch_deduplication_and_version_conflict(self) -> None:
        transport = _FakeTransport(
            [_json_response(200, {"status": 200, "data": {"DB_HOST": "localhost"}})]
        )
        client = Client(_make_config(transport))

        deadline = time.monotonic() + 5.0
        result = client._fetch_batch_values(
            [("db_host", 2), ("DB HOST", 2)],
            deadline=deadline,
            cancel=None,
        )
        assert result == {"DB_HOST": "localhost"}
        req_body = transport.requests[0].body
        assert req_body is not None
        assert json.loads(req_body.decode("utf-8")) == {
            "variables": [{"name": "DB_HOST", "version": 2}]
        }

        with pytest.raises(YilyError) as exc_info:
            client._fetch_batch_values(
                [("db_host", 1), ("DB HOST", 2)],
                deadline=deadline,
                cancel=None,
            )
        assert exc_info.value.code is YilyErrorCode.CONFLICTING_VARIABLE_VERSION


class TestClientGetAll:
    def test_get_all_lists_then_fetches_batch_under_single_deadline(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        now = 100.0
        monkeypatch.setattr(time, "monotonic", lambda: now)

        transport = _FakeTransport(
            [
                _json_response(
                    200,
                    {
                        "status": 200,
                        "data": [{"name": "DB_HOST"}, {"name": "EMPTY_VAR"}],
                    },
                ),
                _json_response(
                    200,
                    {
                        "status": 200,
                        "data": {"DB_HOST": "localhost", "EMPTY_VAR": ""},
                    },
                ),
            ]
        )
        client = Client(_make_config(transport))
        result = client.get_all()

        assert result == {"DB_HOST": "localhost", "EMPTY_VAR": ""}
        assert len(transport.requests) == 2

        list_req, batch_req = transport.requests
        assert list_req.method == "GET"
        assert (
            list_req.url
            == f"{VALID_BASE_URL}/api/v1/environments/{VALID_ENV_ID}/variables"
        )
        assert batch_req.method == "POST"
        assert (
            batch_req.url
            == f"{VALID_BASE_URL}/api/v1/environments/{VALID_ENV_ID}/variables/values"
        )
        assert list_req.deadline == 105.0
        assert batch_req.deadline == 105.0

    @pytest.mark.parametrize(
        "payload",
        [
            {"status": 200, "data": []},
            {"status": 200, "data": None},
            {"status": 200},
        ],
    )
    def test_get_all_empty_environment_short_circuits_without_post(
        self,
        payload: dict[str, object],
    ) -> None:
        transport = _FakeTransport([_json_response(200, payload)])
        client = Client(_make_config(transport))

        assert client.get_all() == {}
        assert len(transport.requests) == 1
        assert transport.requests[0].method == "GET"

    @pytest.mark.parametrize(
        "bad_payload",
        [
            {"status": 200, "data": {}},
            {"status": 200, "data": [None]},
            {"status": 200, "data": ["DB_HOST"]},
            {"status": 200, "data": [{}]},
            {"status": 200, "data": [{"name": ""}]},
            {"status": 200, "data": [{"name": 123}]},
        ],
    )
    def test_get_all_rejects_malformed_variable_list_strictly(
        self,
        bad_payload: dict[str, object],
    ) -> None:
        transport = _FakeTransport([_json_response(200, bad_payload)])
        client = Client(_make_config(transport))

        with pytest.raises(YilyError) as exc_info:
            client.get_all()
        assert exc_info.value.code is YilyErrorCode.DECODE_FAILED

    def test_get_all_enforces_shared_deadline_across_both_requests(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        class RecordingTransport:
            def __init__(self) -> None:
                self.calls = 0

            def send(self, request: TransportRequest) -> TransportResponse:
                self.calls += 1
                if self.calls == 1:
                    return _json_response(
                        200, {"status": 200, "data": [{"name": "DB_HOST"}]}
                    )
                raise AssertionError("second request should not be sent")

        calls = 0

        def monotonic() -> float:
            nonlocal calls
            calls += 1
            # 1: get_all computes deadline = 100.0 + 5.0 = 105.0
            # 2: send_request pre-check for GET -> 100.0 (ok)
            # 3: send_request post-check for GET -> 104.0 (ok)
            # 4: send_request pre-check for POST -> 105.1 (expired!)
            return (100.0, 100.0, 104.0, 105.1)[min(calls - 1, 3)]

        monkeypatch.setattr(time, "monotonic", monotonic)
        transport = RecordingTransport()
        cfg = Config(
            base_url=VALID_BASE_URL,
            environment_id=VALID_ENV_ID,
            token=VALID_TOKEN,
            timeout=5.0,
            transport=transport,
        )
        client = Client(cfg)

        with pytest.raises(YilyError) as exc_info:
            client.get_all()
        assert exc_info.value.code is YilyErrorCode.REQUEST_FAILED
        assert transport.calls == 1

    def test_get_all_cancels_before_second_request(self) -> None:
        cancel = threading.Event()

        class CancelAfterListTransport:
            def __init__(self) -> None:
                self.calls = 0

            def send(self, request: TransportRequest) -> TransportResponse:
                self.calls += 1
                cancel.set()
                return _json_response(
                    200, {"status": 200, "data": [{"name": "DB_HOST"}]}
                )

        transport = CancelAfterListTransport()
        cfg = Config(
            base_url=VALID_BASE_URL,
            environment_id=VALID_ENV_ID,
            token=VALID_TOKEN,
            transport=transport,
        )
        client = Client(cfg)

        with pytest.raises(YilyError) as exc_info:
            client.get_all(cancel=cancel)
        assert exc_info.value.code is YilyErrorCode.REQUEST_FAILED
        assert transport.calls == 1


@contextmanager
def _run_yily_test_server(
    handler_cls: type[BaseHTTPRequestHandler],
) -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2.0)


class TestClientHTTPIntegration:
    def test_end_to_end_get_get_version_get_all_with_base_path(self) -> None:
        recorded_auth: list[str | None] = []

        class YilyHandler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                recorded_auth.append(self.headers.get("Authorization"))
                expected = f"/yily/api/v1/environments/{VALID_ENV_ID}/variables"
                if self.path != expected:
                    self._send_json(404, {"code": "NOT_FOUND", "message": "bad path"})
                    return
                self._send_json(
                    200,
                    {
                        "status": 200,
                        "data": [{"name": "DB_HOST"}, {"name": "DB_PORT"}],
                    },
                )

            def do_POST(self) -> None:
                recorded_auth.append(self.headers.get("Authorization"))
                expected = f"/yily/api/v1/environments/{VALID_ENV_ID}/variables/values"
                if self.path != expected:
                    self._send_json(404, {"code": "NOT_FOUND", "message": "bad path"})
                    return
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                variables = body["variables"]

                if variables == [{"name": "DB_HOST", "version": 2}]:
                    self._send_json(200, {"status": 200, "data": {"DB_HOST": "old"}})
                    return
                if variables == [{"name": "DB_HOST", "version": 99}]:
                    self._send_json(
                        404,
                        {
                            "status": 404,
                            "code": "VARIABLE_VERSION_NOT_FOUND",
                            "message": "version not found",
                        },
                    )
                    return

                store = {"DB_HOST": "localhost", "DB_PORT": "5432"}
                data = {
                    entry["name"]: store[entry["name"]]
                    for entry in variables
                    if entry["name"] in store
                }
                self._send_json(200, {"status": 200, "data": data})

            def _send_json(self, status: int, payload: object) -> None:
                raw = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, format: str, *args: object) -> None:
                return

        with _run_yily_test_server(YilyHandler) as server_url:
            cfg = Config(
                base_url=f"{server_url}/yily/",
                environment_id=VALID_ENV_ID,
                token=VALID_TOKEN,
            )
            client = Client(cfg)

            assert client.get("db_host") == "localhost"
            assert client.get_version("db_host", 2) == "old"
            assert client.get_all() == {"DB_HOST": "localhost", "DB_PORT": "5432"}

            with pytest.raises(YilyError) as missing_exc:
                client.get("UNKNOWN_VAR")
            assert missing_exc.value.code is YilyErrorCode.VARIABLE_NOT_FOUND

            with pytest.raises(APIError) as ver_exc:
                client.get_version("db_host", 99)
            assert ver_exc.value.code is YilyErrorCode.NOT_FOUND
            assert ver_exc.value.status_code == 404
            assert ver_exc.value.api_code == "VARIABLE_VERSION_NOT_FOUND"

        assert all(auth == f"Bearer {VALID_TOKEN}" for auth in recorded_auth)

    def test_http_401_and_500_integration(self) -> None:
        class ErrorHandler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                raw = b'{"code":"UNAUTHORIZED","message":"invalid token"}'
                self.send_response(401)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_POST(self) -> None:
                raw = b"upstream error"
                self.send_response(500)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, format: str, *args: object) -> None:
                return

        with _run_yily_test_server(ErrorHandler) as server_url:
            client = Client(
                Config(
                    base_url=server_url,
                    environment_id=VALID_ENV_ID,
                    token=VALID_TOKEN,
                )
            )
            with pytest.raises(APIError) as exc_401:
                client.get_all()
            assert exc_401.value.code is YilyErrorCode.UNAUTHORIZED
            assert exc_401.value.status_code == 401
            assert exc_401.value.api_code == "UNAUTHORIZED"

            with pytest.raises(APIError) as exc_500:
                client.get("DB_HOST")
            assert exc_500.value.code is YilyErrorCode.API_ERROR
            assert exc_500.value.status_code == 500
            assert "upstream error" not in exc_500.value.message
