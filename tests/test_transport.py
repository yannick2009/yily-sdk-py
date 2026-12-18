from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

import yily
from yily import (
    Transport,
    TransportRequest,
    TransportResponse,
    YilyError,
    YilyErrorCode,
)
from yily._transport import (
    DEFAULT_MAX_RESPONSE_BYTES,
    StdlibHTTPTransport,
    send_request,
    validate_request_url,
    validate_transport,
)


@contextmanager
def _run_test_server(
    handler_cls: type[BaseHTTPRequestHandler],
) -> Iterator[tuple[str, ThreadingHTTPServer]]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}", server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2.0)


def test_public_exports_and_secret_safe_repr() -> None:
    assert yily.Transport is Transport
    assert yily.TransportRequest is TransportRequest
    assert yily.TransportResponse is TransportResponse
    assert {"Transport", "TransportRequest", "TransportResponse"}.issubset(
        set(yily.__all__)
    )

    secret_token = "yily_super_secret_token"
    secret_body = b"very_secret_payload"
    req = TransportRequest(
        method="POST",
        url="https://yily.example.com/api/v1/test",
        deadline=time.monotonic() + 5.0,
        headers={"Authorization": f"Bearer {secret_token}"},
        body=secret_body,
    )
    resp = TransportResponse(
        status_code=200,
        headers={"content-type": ("application/json",)},
        body=secret_body,
    )

    assert secret_token not in repr(req)
    assert "very_secret_payload" not in repr(req)
    assert "very_secret_payload" not in repr(resp)
    assert req.max_response_bytes == DEFAULT_MAX_RESPONSE_BYTES


class TestTransportValidation:
    def test_valid_transport_passes(self) -> None:
        validate_transport(StdlibHTTPTransport())

    @pytest.mark.parametrize("bad_transport", [None, 123, object(), "not-a-transport"])
    def test_missing_send_raises_invalid_transport(
        self,
        bad_transport: object,
    ) -> None:
        with pytest.raises(YilyError) as exc_info:
            validate_transport(bad_transport)
        assert exc_info.value.code is YilyErrorCode.INVALID_TRANSPORT

    def test_non_callable_send_attribute_raises_invalid_transport(self) -> None:
        class BrokenTransport:
            send = 42

        with pytest.raises(YilyError) as exc_info:
            validate_transport(BrokenTransport())
        assert exc_info.value.code is YilyErrorCode.INVALID_TRANSPORT


class TestURLValidation:
    @pytest.mark.parametrize(
        "url",
        [
            "https://yily.example.com/api/v1/environments/ENV123/variables",
            "https://yily.example.com:8443/custom/api/v1/test?k=v",
            "http://127.0.0.1:8080/api/v1/test",
            "http://127.0.0.2/api/v1/test",
            "http://[::1]:8080/api/v1/test",
        ],
    )
    def test_allowed_urls_by_default(self, url: str) -> None:
        parsed = validate_request_url(url)
        assert parsed.hostname is not None

    @pytest.mark.parametrize(
        "url",
        [
            "http://yily.example.com/api/v1/test",
            "http://localhost:8080/api/v1/test",
            "http://yily:8080/api/v1/test",
            "http://192.168.1.10:8080/api/v1/test",
            "http://[::ffff:127.0.0.1]:8080/api/v1/test",
        ],
    )
    def test_non_loopback_http_rejected_by_default_and_allowed_with_opt_in(
        self,
        url: str,
    ) -> None:
        with pytest.raises(YilyError) as exc_info:
            validate_request_url(url)
        assert exc_info.value.code is YilyErrorCode.INVALID_BASE_URL

        parsed = validate_request_url(url, allow_insecure_http=True)
        assert parsed.hostname is not None

    @pytest.mark.parametrize(
        "url",
        [
            "",
            "   ",
            "/relative/path",
            "ftp://example.com/resource",
            "https://",
            "https://user:pass@yily.example.com/api",
            "https://user@yily.example.com/api",
            "http://user:pass@127.0.0.1:8080/api",
            "https://yily.example.com/api#frag",
            "https://yily.example.com/api#",
            "https://yily.example.com:99999/api",
            "http://[::1/",
            "http://[invalid]/api",
            "https://yily.example.com/my path",
            " https://yily.example.com/api",
            "https://yily.example.com/api\r\nX-Injected: 1",
            "https://yily.example.com/api\n",
            "https://yily.example.com/api\x00",
            "https://yily.example.com/api\x7f",
        ],
    )
    def test_invalid_urls_always_rejected(self, url: str) -> None:
        with pytest.raises(YilyError) as exc_info:
            validate_request_url(url, allow_insecure_http=True)
        assert exc_info.value.code is YilyErrorCode.INVALID_BASE_URL

    @pytest.mark.parametrize("bad_flag", ["yes", 1, 0, None])
    def test_non_bool_allow_insecure_http_is_rejected(
        self,
        bad_flag: object,
    ) -> None:
        with pytest.raises(YilyError) as exc_info:
            validate_request_url(
                "http://yily.example.com/api",
                allow_insecure_http=bad_flag,  # type: ignore[arg-type]
            )
        assert exc_info.value.code is YilyErrorCode.INVALID_BASE_URL


class TestStdlibHTTPTransport:
    def test_successful_post_headers_and_duplicate_set_cookie_preserved(self) -> None:
        captured: dict[str, object] = {}

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                captured["path"] = self.path
                captured["body"] = self.rfile.read(length)
                captured["accept_encoding"] = self.headers.get("Accept-Encoding")
                captured["auth"] = self.headers.get("Authorization")

                payload = b'{"status":200,"data":{"K":"V"}}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Set-Cookie", "a=1; HttpOnly")
                self.send_header("Set-Cookie", "b=2; Secure")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, format: str, *args: object) -> None:
                return

        with _run_test_server(Handler) as (base_url, _):
            req = TransportRequest(
                method="POST",
                url=f"{base_url}/api/v1/environments/ENV123/variables/values",
                deadline=time.monotonic() + 5.0,
                headers={
                    "Authorization": "Bearer yily_testtoken",
                    "Content-Type": "application/json",
                },
                body=b'{"variables":[{"name":"K"}]}',
            )
            resp = send_request(StdlibHTTPTransport(), req)

        assert resp.status_code == 200
        assert resp.body == b'{"status":200,"data":{"K":"V"}}'
        assert resp.header("Content-Type") == "application/json"
        assert resp.headers["set-cookie"] == ("a=1; HttpOnly", "b=2; Secure")
        assert captured["accept_encoding"] == "identity"
        assert captured["auth"] == "Bearer yily_testtoken"
        assert captured["body"] == b'{"variables":[{"name":"K"}]}'

    @pytest.mark.parametrize("status_code", [400, 401, 404, 500, 503])
    def test_http_4xx_and_5xx_returned_as_normal_responses(
        self,
        status_code: int,
    ) -> None:
        calls = 0

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                nonlocal calls
                calls += 1
                payload = f'{{"status":{status_code},"message":"err"}}'.encode()
                self.send_response(status_code)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, format: str, *args: object) -> None:
                return

        with _run_test_server(Handler) as (base_url, _):
            req = TransportRequest(
                method="GET",
                url=f"{base_url}/api/v1/test",
                deadline=time.monotonic() + 5.0,
            )
            resp = send_request(StdlibHTTPTransport(), req)

        assert resp.status_code == status_code
        assert calls == 1  # no automatic retry

    def test_redirects_are_not_followed(self) -> None:
        calls = 0

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                nonlocal calls
                calls += 1
                self.send_response(302)
                self.send_header("Location", "/target")
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, format: str, *args: object) -> None:
                return

        with _run_test_server(Handler) as (base_url, _):
            req = TransportRequest(
                method="GET",
                url=f"{base_url}/start",
                deadline=time.monotonic() + 5.0,
            )
            resp = send_request(StdlibHTTPTransport(), req)

        assert resp.status_code == 302
        assert resp.header("location") == "/target"
        assert calls == 1

    def test_max_response_bytes_rejected_via_content_length(self) -> None:
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                payload = b"x" * 100
                self.send_response(200)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, format: str, *args: object) -> None:
                return

        with _run_test_server(Handler) as (base_url, _):
            req = TransportRequest(
                method="GET",
                url=f"{base_url}/large",
                deadline=time.monotonic() + 5.0,
                max_response_bytes=50,
            )
            with pytest.raises(YilyError) as exc_info:
                send_request(StdlibHTTPTransport(), req)
            assert exc_info.value.code is YilyErrorCode.REQUEST_FAILED

    def test_malformed_content_length_falls_back_to_bounded_body_read(self) -> None:
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                self.send_response(200)
                self.send_header("Content-Length", "not-a-number")
                self.end_headers()
                self.wfile.write(b"1234567890")

            def log_message(self, format: str, *args: object) -> None:
                return

        with _run_test_server(Handler) as (base_url, _):
            ok_req = TransportRequest(
                method="GET",
                url=f"{base_url}/malformed-cl",
                deadline=time.monotonic() + 5.0,
                max_response_bytes=10,
            )
            resp = send_request(StdlibHTTPTransport(), ok_req)
            assert resp.body == b"1234567890"

            too_big_req = TransportRequest(
                method="GET",
                url=f"{base_url}/malformed-cl",
                deadline=time.monotonic() + 5.0,
                max_response_bytes=5,
            )
            with pytest.raises(YilyError) as exc_info:
                send_request(StdlibHTTPTransport(), too_big_req)
            assert exc_info.value.code is YilyErrorCode.REQUEST_FAILED

    def test_huge_content_length_rejected_without_value_error(self) -> None:
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                self.send_response(200)
                self.send_header("Content-Length", "9" * 5000)
                self.end_headers()
                self.wfile.write(b"ok")

            def log_message(self, format: str, *args: object) -> None:
                return

        with _run_test_server(Handler) as (base_url, _):
            req = TransportRequest(
                method="GET",
                url=f"{base_url}/huge-cl",
                deadline=time.monotonic() + 5.0,
                max_response_bytes=100,
            )
            with pytest.raises(YilyError) as exc_info:
                send_request(StdlibHTTPTransport(), req)
            assert exc_info.value.code is YilyErrorCode.REQUEST_FAILED

    def test_max_response_bytes_rejected_during_streaming_without_content_length(
        self,
    ) -> None:
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"a" * 30)
                self.wfile.flush()
                self.wfile.write(b"b" * 30)
                self.wfile.flush()

            def log_message(self, format: str, *args: object) -> None:
                return

        with _run_test_server(Handler) as (base_url, _):
            ok_req = TransportRequest(
                method="GET",
                url=f"{base_url}/stream",
                deadline=time.monotonic() + 5.0,
                max_response_bytes=60,
            )
            resp = send_request(StdlibHTTPTransport(), ok_req)
            assert len(resp.body) == 60

            too_big_req = TransportRequest(
                method="GET",
                url=f"{base_url}/stream",
                deadline=time.monotonic() + 5.0,
                max_response_bytes=59,
            )
            with pytest.raises(YilyError) as exc_info:
                send_request(StdlibHTTPTransport(), too_big_req)
            assert exc_info.value.code is YilyErrorCode.REQUEST_FAILED

    def test_timeout_on_slow_headers_and_slow_body(self) -> None:
        release = threading.Event()

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                if self.path == "/slow-headers":
                    release.wait(timeout=2.0)
                    with suppress(OSError):
                        self.send_response(200)
                        self.send_header("Content-Length", "2")
                        self.end_headers()
                        self.wfile.write(b"ok")
                else:
                    self.send_response(200)
                    self.send_header("Content-Length", "10")
                    self.end_headers()
                    self.wfile.write(b"12345")
                    self.wfile.flush()
                    release.wait(timeout=2.0)
                    with suppress(OSError):
                        self.wfile.write(b"67890")

            def log_message(self, format: str, *args: object) -> None:
                return

        with _run_test_server(Handler) as (base_url, _):
            try:
                for path in ("/slow-headers", "/slow-body"):
                    req = TransportRequest(
                        method="GET",
                        url=f"{base_url}{path}",
                        deadline=time.monotonic() + 0.15,
                    )
                    with pytest.raises(YilyError) as exc_info:
                        send_request(StdlibHTTPTransport(), req)
                    assert exc_info.value.code is YilyErrorCode.REQUEST_FAILED
            finally:
                release.set()

    def test_cancellation_between_chunks(self) -> None:
        cancel = threading.Event()
        first_chunk_sent = threading.Event()

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"x" * (64 * 1024))
                self.wfile.flush()
                first_chunk_sent.set()
                cancel.wait(timeout=2.0)
                with suppress(OSError):
                    self.wfile.write(b"y" * (64 * 1024))
                    self.wfile.flush()

            def log_message(self, format: str, *args: object) -> None:
                return

        def trigger_cancel() -> None:
            if first_chunk_sent.wait(timeout=2.0):
                cancel.set()

        canceller = threading.Thread(target=trigger_cancel, daemon=True)
        canceller.start()

        with _run_test_server(Handler) as (base_url, _):
            req = TransportRequest(
                method="GET",
                url=f"{base_url}/chunked",
                deadline=time.monotonic() + 5.0,
                cancel=cancel,
            )
            with pytest.raises(YilyError) as exc_info:
                send_request(StdlibHTTPTransport(), req)
            assert exc_info.value.code is YilyErrorCode.REQUEST_FAILED

        canceller.join(timeout=2.0)


class TestSendRequestWithCustomTransport:
    def test_pre_expired_deadline_and_pre_cancelled_never_invoke_transport(
        self,
    ) -> None:
        called = False

        class RecordingTransport:
            def send(self, request: TransportRequest) -> TransportResponse:
                nonlocal called
                called = True
                return TransportResponse(200, {}, b"")

        expired_req = TransportRequest(
            method="GET",
            url="https://yily.example.com/api",
            deadline=time.monotonic() - 1.0,
        )
        with pytest.raises(YilyError) as exc_info:
            send_request(RecordingTransport(), expired_req)
        assert exc_info.value.code is YilyErrorCode.REQUEST_FAILED
        assert not called

        cancel = threading.Event()
        cancel.set()
        cancelled_req = TransportRequest(
            method="GET",
            url="https://yily.example.com/api",
            deadline=time.monotonic() + 5.0,
            cancel=cancel,
        )
        with pytest.raises(YilyError) as exc_info:
            send_request(RecordingTransport(), cancelled_req)
        assert exc_info.value.code is YilyErrorCode.REQUEST_FAILED
        assert not called

    def test_non_finite_and_overflow_deadline_raises_invalid_timeout(self) -> None:
        class DummyTransport:
            def send(self, request: TransportRequest) -> TransportResponse:
                return TransportResponse(200, {}, b"")

        for bad_deadline in (
            float("inf"),
            float("nan"),
            float("-inf"),
            10**400,
            -(10**400),
            True,
            "5.0",
        ):
            req = TransportRequest(
                method="GET",
                url="https://yily.example.com/api",
                deadline=bad_deadline,  # type: ignore[arg-type]
            )
            with pytest.raises(YilyError) as exc_info:
                send_request(DummyTransport(), req)
            assert exc_info.value.code is YilyErrorCode.INVALID_TIMEOUT

    @pytest.mark.parametrize(
        ("bad_request", "expected_code"),
        [
            ("not-a-request", YilyErrorCode.REQUEST_FAILED),
            (
                TransportRequest(
                    method="",
                    url="https://yily.example.com/api",
                    deadline=time.monotonic() + 5.0,
                ),
                YilyErrorCode.REQUEST_FAILED,
            ),
            (
                TransportRequest(
                    method="GET TEST",
                    url="https://yily.example.com/api",
                    deadline=time.monotonic() + 5.0,
                ),
                YilyErrorCode.REQUEST_FAILED,
            ),
            (
                TransportRequest(
                    method="GET\r\nX-Injected: 1",
                    url="https://yily.example.com/api",
                    deadline=time.monotonic() + 5.0,
                ),
                YilyErrorCode.REQUEST_FAILED,
            ),
            (
                TransportRequest(
                    method="GET",
                    url="https://yily.example.com/api",
                    deadline=time.monotonic() + 5.0,
                    headers={"Bad Header": "value"},
                ),
                YilyErrorCode.REQUEST_FAILED,
            ),
            (
                TransportRequest(
                    method="GET",
                    url="https://yily.example.com/api",
                    deadline=time.monotonic() + 5.0,
                    headers={"X-Test": "ok\r\nX-Injected: 1"},
                ),
                YilyErrorCode.REQUEST_FAILED,
            ),
            (
                TransportRequest(
                    method="GET",
                    url="https://yily.example.com/api",
                    deadline=time.monotonic() + 5.0,
                    headers={"X-Test": "price 10€"},
                ),
                YilyErrorCode.REQUEST_FAILED,
            ),
            (
                TransportRequest(
                    method="GET",
                    url="https://yily.example.com/api",
                    deadline=time.monotonic() + 5.0,
                    headers={"": "value"},
                ),
                YilyErrorCode.REQUEST_FAILED,
            ),
            (
                TransportRequest(
                    method="GET",
                    url="https://yily.example.com/api",
                    deadline=time.monotonic() + 5.0,
                    headers="bad",  # type: ignore[arg-type]
                ),
                YilyErrorCode.REQUEST_FAILED,
            ),
            (
                TransportRequest(
                    method="GET",
                    url="https://yily.example.com/api",
                    deadline=time.monotonic() + 5.0,
                    body="not-bytes",  # type: ignore[arg-type]
                ),
                YilyErrorCode.REQUEST_FAILED,
            ),
            (
                TransportRequest(
                    method="GET",
                    url="https://yily.example.com/api",
                    deadline=time.monotonic() + 5.0,
                    cancel="not-an-event",  # type: ignore[arg-type]
                ),
                YilyErrorCode.REQUEST_FAILED,
            ),
            (
                TransportRequest(
                    method="GET",
                    url="http://yily.example.com/api",
                    deadline=time.monotonic() + 5.0,
                    allow_insecure_http="yes",  # type: ignore[arg-type]
                ),
                YilyErrorCode.INVALID_BASE_URL,
            ),
        ],
    )
    def test_invalid_request_fields_raise_yily_error(
        self,
        bad_request: object,
        expected_code: YilyErrorCode,
    ) -> None:
        class DummyTransport:
            def send(self, request: TransportRequest) -> TransportResponse:
                return TransportResponse(200, {}, b"")

        with pytest.raises(YilyError) as exc_info:
            send_request(
                DummyTransport(),
                bad_request,  # type: ignore[arg-type]
            )
        assert exc_info.value.code is expected_code

    def test_post_call_deadline_and_cancel_checks_reject_late_custom_transport(
        self,
    ) -> None:
        class SlowCustomTransport:
            def send(self, request: TransportRequest) -> TransportResponse:
                time.sleep(0.05)
                return TransportResponse(200, {}, b"ok")

        req = TransportRequest(
            method="GET",
            url="https://yily.example.com/api",
            deadline=time.monotonic() + 0.01,
        )
        with pytest.raises(YilyError) as exc_info:
            send_request(SlowCustomTransport(), req)
        assert exc_info.value.code is YilyErrorCode.REQUEST_FAILED

        cancel = threading.Event()

        class CancellingTransport:
            def send(self, request: TransportRequest) -> TransportResponse:
                if request.cancel is not None:
                    request.cancel.set()
                return TransportResponse(200, {}, b"ok")

        req_cancel = TransportRequest(
            method="GET",
            url="https://yily.example.com/api",
            deadline=time.monotonic() + 5.0,
            cancel=cancel,
        )
        with pytest.raises(YilyError) as exc_info:
            send_request(CancellingTransport(), req_cancel)
        assert exc_info.value.code is YilyErrorCode.REQUEST_FAILED

    def test_custom_transport_header_normalization_and_size_safety_net(self) -> None:
        class CustomTransport:
            def send(self, request: TransportRequest) -> TransportResponse:
                return TransportResponse(
                    status_code=200,
                    headers={
                        "Content-Type": ("application/json",),
                        "Set-Cookie": ("a=1",),
                        "set-cookie": ("b=2",),
                    },
                    body=b"12345",
                )

        req = TransportRequest(
            method="GET",
            url="https://yily.example.com/api",
            deadline=time.monotonic() + 5.0,
            max_response_bytes=5,
        )
        resp = send_request(CustomTransport(), req)
        assert resp.header("content-type") == "application/json"
        assert resp.headers["set-cookie"] == ("a=1", "b=2")

        small_req = TransportRequest(
            method="GET",
            url="https://yily.example.com/api",
            deadline=time.monotonic() + 5.0,
            max_response_bytes=4,
        )
        with pytest.raises(YilyError) as exc_info:
            send_request(CustomTransport(), small_req)
        assert exc_info.value.code is YilyErrorCode.REQUEST_FAILED

    @pytest.mark.parametrize(
        "bad_response",
        [
            "not-a-response",
            TransportResponse(status_code=99, headers={}, body=b""),
            TransportResponse(status_code=600, headers={}, body=b""),
            TransportResponse(
                status_code=True,
                headers={},
                body=b"",
            ),
            TransportResponse(
                status_code=200,
                headers={},
                body="not-bytes",  # type: ignore[arg-type]
            ),
            TransportResponse(
                status_code=200,
                headers={"x-test": "not-a-tuple"},  # type: ignore[dict-item]
                body=b"",
            ),
            TransportResponse(
                status_code=200,
                headers={"": ("value",)},
                body=b"",
            ),
            TransportResponse(
                status_code=200,
                headers={"Bad Header": ("value",)},
                body=b"",
            ),
            TransportResponse(
                status_code=200,
                headers={"x-test": ("ok\r\nInjected: 1",)},
                body=b"",
            ),
            TransportResponse(
                status_code=200,
                headers={"x-test": ("bad\x00value",)},
                body=b"",
            ),
            TransportResponse(
                status_code=200,
                headers={"x-test": ("price 10€",)},
                body=b"",
            ),
        ],
    )
    def test_malformed_custom_transport_response_raises_invalid_transport(
        self,
        bad_response: object,
    ) -> None:
        class BadResponseTransport:
            def send(self, request: TransportRequest) -> TransportResponse:
                return bad_response  # type: ignore[return-value]

        req = TransportRequest(
            method="GET",
            url="https://yily.example.com/api",
            deadline=time.monotonic() + 5.0,
        )
        with pytest.raises(YilyError) as exc_info:
            send_request(BadResponseTransport(), req)
        assert exc_info.value.code is YilyErrorCode.INVALID_TRANSPORT

    def test_unexpected_transport_exception_is_wrapped_without_leaking_token(
        self,
    ) -> None:
        secret = "yily_secret_token_999"

        class FailingTransport:
            def send(self, request: TransportRequest) -> TransportResponse:
                raise RuntimeError(f"low-level error with {secret}")

        req = TransportRequest(
            method="GET",
            url="https://yily.example.com/api",
            deadline=time.monotonic() + 5.0,
            headers={"Authorization": f"Bearer {secret}"},
        )
        with pytest.raises(YilyError) as exc_info:
            send_request(FailingTransport(), req)
        assert exc_info.value.code is YilyErrorCode.REQUEST_FAILED
        assert secret not in exc_info.value.message
