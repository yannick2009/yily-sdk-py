"""Unit tests for Client core, get(), and get_version()."""

from __future__ import annotations

import json
import threading
import time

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
