"""Unit and HTTP integration tests for Var, dataclass inspection, and Client.load()."""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import InitVar, dataclass, field, make_dataclass
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Annotated, ClassVar

import pytest

import yily
from yily import (
    APIError,
    Client,
    Config,
    TransportRequest,
    TransportResponse,
    Var,
    YilyError,
    YilyErrorCode,
)
from yily._conversions import MAX_INT64
from yily._loader import FieldSpec, inspect_dataclass


@dataclass(frozen=True)
class _FullConfig:
    host: Annotated[str, Var("db host")]
    port: Annotated[int, Var("DB_PORT")]
    ratio: Annotated[float, Var("RATIO")]
    debug: Annotated[bool, Var("DEBUG")]
    timeout: Annotated[timedelta, Var("TIMEOUT")]
    legacy_key: Annotated[str, Var("API_KEY", version=2), "extra metadata"]
    local_flag: bool = False
    tags: list[str] = field(default_factory=list)
    computed: str = field(init=False)
    class_attr: ClassVar[int] = 42


@dataclass
class _NoMappedFields:
    debug: bool = True
    retries: int = 3
    derived: str = field(init=False, default="ok")


@dataclass
class _SharedVariableSameVersion:
    raw_port: Annotated[str, Var("DB_PORT", version=3)]
    port_num: Annotated[int, Var("db port", version=3)]


@dataclass
class _ConflictingVersions:
    a: Annotated[str, Var("API_KEY")]
    b: Annotated[str, Var("api_key", version=2)]


@dataclass
class _MultipleVarMarkers:
    host: Annotated[str, Var("A"), Var("B")]


@dataclass
class _UnmappedWithoutDefault:
    host: Annotated[str, Var("DB_HOST")]
    missing_default: int


@dataclass
class _MappedInitFalse:
    host: Annotated[str, Var("DB_HOST")] = field(init=False, default="")


@dataclass
class _WithInitVar:
    host: Annotated[str, Var("DB_HOST")]
    extra: InitVar[int] = 0


@dataclass
class _WithAnnotatedInitVar:
    host: Annotated[str, Var("DB_HOST")]
    extra: Annotated[InitVar[str], "meta"] = "x"


@dataclass
class _WithOptionalType:
    host: Annotated[str | None, Var("DB_HOST")]


@dataclass
class _WithListType:
    items: Annotated[list[str], Var("ITEMS")]


@dataclass
class _WithUnresolvableForwardRef:
    host: Annotated[NonExistentType, Var("DB_HOST")]  # type: ignore[name-defined]  # noqa: F821


def test_public_var_export_and_declarative_construction() -> None:
    assert yily.Var is Var
    assert "Var" in yily.__all__

    # Var is purely declarative: validation happens during inspection.
    v1 = Var("DB_HOST")
    assert v1.name == "DB_HOST"
    assert v1.version is None

    v2 = Var("DB_HOST", version=2)
    assert v2.version == 2

    # version is keyword-only.
    with pytest.raises(TypeError):
        Var("DB_HOST", 2)  # type: ignore[call-arg]

    # Invalid values can be constructed declaratively without raising yet.
    assert Var("").name == ""
    assert Var("DB_HOST", version=0).version == 0


class TestInspectDataclass:
    def test_valid_dataclass_with_all_supported_types_and_unmapped_fields(
        self,
    ) -> None:
        specs = inspect_dataclass(_FullConfig)
        assert specs == (
            FieldSpec("host", "DB_HOST", 0, str),
            FieldSpec("port", "DB_PORT", 0, int),
            FieldSpec("ratio", "RATIO", 0, float),
            FieldSpec("debug", "DEBUG", 0, bool),
            FieldSpec("timeout", "TIMEOUT", 0, timedelta),
            FieldSpec("legacy_key", "API_KEY", 2, str),
        )

    def test_dataclass_without_mapped_fields_returns_empty_specs(self) -> None:
        assert inspect_dataclass(_NoMappedFields) == ()

    def test_shared_variable_same_version_is_allowed(self) -> None:
        specs = inspect_dataclass(_SharedVariableSameVersion)
        assert specs == (
            FieldSpec("raw_port", "DB_PORT", 3, str),
            FieldSpec("port_num", "DB_PORT", 3, int),
        )

    def test_max_int64_version_is_accepted(self) -> None:
        @dataclass
        class MaxVersionConfig:
            key: Annotated[str, Var("API_KEY", version=MAX_INT64)]

        assert inspect_dataclass(MaxVersionConfig) == (
            FieldSpec("key", "API_KEY", MAX_INT64, str),
        )

    def test_variable_name_is_normalized(self) -> None:
        @dataclass
        class NormalizedConfig:
            host: Annotated[str, Var("db host")]

        assert inspect_dataclass(NormalizedConfig) == (
            FieldSpec("host", "DB_HOST", 0, str),
        )

    @pytest.mark.parametrize(
        "bad_target",
        [
            None,
            dict,
            int,
            "not-a-class",
            _NoMappedFields(),  # instance, not class
        ],
    )
    def test_non_dataclass_type_raises_invalid_field(
        self,
        bad_target: object,
    ) -> None:
        with pytest.raises(YilyError) as exc_info:
            inspect_dataclass(bad_target)
        assert exc_info.value.code is YilyErrorCode.INVALID_FIELD

    def test_plain_class_raises_invalid_field(self) -> None:
        class Plain:
            host: Annotated[str, Var("DB_HOST")]

        with pytest.raises(YilyError) as exc_info:
            inspect_dataclass(Plain)
        assert exc_info.value.code is YilyErrorCode.INVALID_FIELD

    def test_multiple_var_markers_raises_invalid_field(self) -> None:
        with pytest.raises(YilyError) as exc_info:
            inspect_dataclass(_MultipleVarMarkers)
        assert exc_info.value.code is YilyErrorCode.INVALID_FIELD

    def test_unmapped_field_without_default_raises_invalid_field(self) -> None:
        with pytest.raises(YilyError) as exc_info:
            inspect_dataclass(_UnmappedWithoutDefault)
        assert exc_info.value.code is YilyErrorCode.INVALID_FIELD

    def test_mapped_init_false_raises_invalid_field(self) -> None:
        with pytest.raises(YilyError) as exc_info:
            inspect_dataclass(_MappedInitFalse)
        assert exc_info.value.code is YilyErrorCode.INVALID_FIELD

    @pytest.mark.parametrize("target", [_WithInitVar, _WithAnnotatedInitVar])
    def test_init_var_rejected_with_invalid_field(self, target: type[object]) -> None:
        with pytest.raises(YilyError) as exc_info:
            inspect_dataclass(target)
        assert exc_info.value.code is YilyErrorCode.INVALID_FIELD

    def test_conflicting_versions_raises_conflicting_variable_version(self) -> None:
        with pytest.raises(YilyError) as exc_info:
            inspect_dataclass(_ConflictingVersions)
        assert exc_info.value.code is YilyErrorCode.CONFLICTING_VARIABLE_VERSION

    @pytest.mark.parametrize("target", [_WithOptionalType, _WithListType])
    def test_unsupported_types_raise_unsupported_type(
        self,
        target: type[object],
    ) -> None:
        with pytest.raises(YilyError) as exc_info:
            inspect_dataclass(target)
        assert exc_info.value.code is YilyErrorCode.UNSUPPORTED_TYPE

    def test_invalid_var_name_raises_invalid_variable_name(self) -> None:
        bad_cls = make_dataclass(
            "BadName",
            [("host", Annotated[str, Var("DB-HOST")])],
        )
        with pytest.raises(YilyError) as exc_info:
            inspect_dataclass(bad_cls)
        assert exc_info.value.code is YilyErrorCode.INVALID_VARIABLE_NAME

    @pytest.mark.parametrize("bad_version", [0, -1, True, 1.0, 1 << 63, 10**400])
    def test_invalid_var_version_raises_invalid_version(
        self,
        bad_version: object,
    ) -> None:
        bad_cls = make_dataclass(
            "BadVersion",
            [
                (
                    "host",
                    Annotated[str, Var("DB_HOST", version=bad_version)],  # type: ignore[arg-type]
                )
            ],
        )
        with pytest.raises(YilyError) as exc_info:
            inspect_dataclass(bad_cls)
        assert exc_info.value.code is YilyErrorCode.INVALID_VERSION

    def test_unresolvable_forward_ref_raises_invalid_field(self) -> None:
        with pytest.raises(YilyError) as exc_info:
            inspect_dataclass(_WithUnresolvableForwardRef)
        assert exc_info.value.code is YilyErrorCode.INVALID_FIELD
        assert "NonExistentType" not in exc_info.value.message


_VALID_BASE_URL = "https://yily.example.com"
_VALID_ENV_ID = "ENV0123456789Ab"
_VALID_TOKEN = "yily_" + "aB09_-" * 5 + "xy"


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


def _make_client(transport: _FakeTransport) -> Client:
    return Client(
        Config(
            base_url=_VALID_BASE_URL,
            environment_id=_VALID_ENV_ID,
            token=_VALID_TOKEN,
            transport=transport,
        )
    )


@dataclass(frozen=True)
class _FrozenAppConfig:
    host: Annotated[str, Var("db host")] = "default-host"
    port: Annotated[int, Var("DB_PORT")] = 3306
    ratio: Annotated[float, Var("RATIO")] = 0.0
    debug: Annotated[bool, Var("DEBUG")] = False
    timeout: Annotated[timedelta, Var("TIMEOUT")] = timedelta(seconds=1)
    legacy_key: Annotated[str, Var("API_KEY", version=2)] = ""
    local_flag: bool = True
    tags: list[str] = field(default_factory=lambda: ["a"])
    summary: str = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "summary", f"{self.host}:{self.port}")


class TestClientLoad:
    def test_load_frozen_dataclass_with_single_batch_and_defaults(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(time, "monotonic", lambda: 200.0)
        transport = _FakeTransport(
            [
                _json_response(
                    200,
                    {
                        "status": 200,
                        "data": {
                            "DB_HOST": "db.internal",
                            "DB_PORT": "5432",
                            "RATIO": "0.75",
                            "DEBUG": "true",
                            "TIMEOUT": "1m30s",
                            "API_KEY": "v2-key",
                        },
                    },
                )
            ]
        )
        client = _make_client(transport)
        cancel = threading.Event()

        loaded = client.load(_FrozenAppConfig, cancel=cancel)

        assert loaded.host == "db.internal"
        assert loaded.port == 5432
        assert loaded.ratio == 0.75
        assert loaded.debug is True
        assert loaded.timeout == timedelta(minutes=1, seconds=30)
        assert loaded.legacy_key == "v2-key"
        # Unmapped fields keep default, default_factory, and init=False behavior.
        assert loaded.local_flag is True
        assert loaded.tags == ["a"]
        assert loaded.summary == "db.internal:5432"

        # Single batch request with shared deadline and cancel forwarded.
        assert len(transport.requests) == 1
        req = transport.requests[0]
        assert req.deadline == 205.0
        assert req.cancel is cancel
        assert req.body is not None
        assert json.loads(req.body.decode("utf-8")) == {
            "variables": [
                {"name": "DB_HOST"},
                {"name": "DB_PORT"},
                {"name": "RATIO"},
                {"name": "DEBUG"},
                {"name": "TIMEOUT"},
                {"name": "API_KEY", "version": 2},
            ]
        }

    def test_load_dataclass_without_mapped_fields_makes_no_network_call(self) -> None:
        transport = _FakeTransport([])
        client = _make_client(transport)

        loaded = client.load(_NoMappedFields)
        assert loaded == _NoMappedFields()
        assert transport.requests == []

    def test_load_deduplicates_shared_variable_and_converts_per_field(self) -> None:
        transport = _FakeTransport(
            [_json_response(200, {"status": 200, "data": {"DB_PORT": "5432"}})]
        )
        client = _make_client(transport)

        loaded = client.load(_SharedVariableSameVersion)
        assert loaded.raw_port == "5432"
        assert loaded.port_num == 5432

        req = transport.requests[0]
        assert req.body is not None
        assert json.loads(req.body.decode("utf-8")) == {
            "variables": [{"name": "DB_PORT", "version": 3}]
        }

    def test_load_accepts_empty_string_value(self) -> None:
        @dataclass
        class EmptyStrConfig:
            banner: Annotated[str, Var("BANNER")]

        transport = _FakeTransport(
            [_json_response(200, {"status": 200, "data": {"BANNER": ""}})]
        )
        client = _make_client(transport)
        assert client.load(EmptyStrConfig).banner == ""

    def test_load_validation_errors_happen_before_any_network_call(self) -> None:
        transport = _FakeTransport([])
        client = _make_client(transport)

        for bad_target, expected_code in (
            (_UnmappedWithoutDefault, YilyErrorCode.INVALID_FIELD),
            (_WithInitVar, YilyErrorCode.INVALID_FIELD),
            (_WithOptionalType, YilyErrorCode.UNSUPPORTED_TYPE),
            (_ConflictingVersions, YilyErrorCode.CONFLICTING_VARIABLE_VERSION),
        ):
            with pytest.raises(YilyError) as exc_info:
                client.load(bad_target)
            assert exc_info.value.code is expected_code

        assert transport.requests == []

    def test_load_is_atomic_on_missing_variable_or_conversion_error(self) -> None:
        constructed = False

        @dataclass
        class AtomicConfig:
            host: Annotated[str, Var("DB_HOST")]
            port: Annotated[int, Var("DB_PORT")]

            def __post_init__(self) -> None:
                nonlocal constructed
                constructed = True

        # Missing variable: constructor is never called.
        transport_missing = _FakeTransport(
            [_json_response(200, {"status": 200, "data": {"DB_HOST": "localhost"}})]
        )
        with pytest.raises(YilyError) as missing_exc:
            _make_client(transport_missing).load(AtomicConfig)
        assert missing_exc.value.code is YilyErrorCode.VARIABLE_NOT_FOUND
        assert not constructed

        # Conversion failure: constructor is never called and secret is not leaked.
        secret_bad_port = "not_a_port_secret_999"
        transport_bad = _FakeTransport(
            [
                _json_response(
                    200,
                    {
                        "status": 200,
                        "data": {"DB_HOST": "localhost", "DB_PORT": secret_bad_port},
                    },
                )
            ]
        )
        with pytest.raises(YilyError) as bad_exc:
            _make_client(transport_bad).load(AtomicConfig)
        assert bad_exc.value.code is YilyErrorCode.INVALID_VALUE
        assert secret_bad_port not in bad_exc.value.message
        assert not constructed

    def test_load_propagates_user_post_init_exception(self) -> None:
        @dataclass
        class ValidatedConfig:
            port: Annotated[int, Var("DB_PORT")]

            def __post_init__(self) -> None:
                if self.port < 1024:
                    raise ValueError("privileged port not allowed")

        transport = _FakeTransport(
            [_json_response(200, {"status": 200, "data": {"DB_PORT": "80"}})]
        )
        with pytest.raises(ValueError, match="privileged port not allowed"):
            _make_client(transport).load(ValidatedConfig)

    def test_load_respects_pre_cancelled_event(self) -> None:
        @dataclass
        class SimpleConfig:
            host: Annotated[str, Var("DB_HOST")]

        transport = _FakeTransport([])
        cancel = threading.Event()
        cancel.set()

        with pytest.raises(YilyError) as exc_info:
            _make_client(transport).load(SimpleConfig, cancel=cancel)
        assert exc_info.value.code is YilyErrorCode.REQUEST_FAILED
        assert transport.requests == []


@contextmanager
def _run_loader_server(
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


class TestClientLoadHTTPIntegration:
    def test_load_end_to_end_over_http(self) -> None:
        class LoaderHandler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                expected = f"/yily/api/v1/environments/{_VALID_ENV_ID}/variables/values"
                if self.path != expected:
                    self._send_json(404, {"code": "NOT_FOUND", "message": "bad path"})
                    return

                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
                variables = payload["variables"]

                if any(v.get("version") == 99 for v in variables):
                    self._send_json(
                        404,
                        {
                            "status": 404,
                            "code": "VARIABLE_VERSION_NOT_FOUND",
                            "message": "version 99 not found",
                        },
                    )
                    return

                self._send_json(
                    200,
                    {
                        "status": 200,
                        "data": {
                            "DB_HOST": "pg.local",
                            "DB_PORT": "5432",
                            "RATIO": "1.25",
                            "DEBUG": "1",
                            "TIMEOUT": "500ms",
                            "API_KEY": "legacy-v2",
                        },
                    },
                )

            def _send_json(self, status: int, payload: object) -> None:
                raw = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, format: str, *args: object) -> None:
                return

        @dataclass
        class MissingVersionConfig:
            key: Annotated[str, Var("API_KEY", version=99)]

        with _run_loader_server(LoaderHandler) as server_url:
            client = Client(
                Config(
                    base_url=f"{server_url}/yily/",
                    environment_id=_VALID_ENV_ID,
                    token=_VALID_TOKEN,
                )
            )
            loaded = client.load(_FrozenAppConfig)
            assert loaded.host == "pg.local"
            assert loaded.port == 5432
            assert loaded.ratio == 1.25
            assert loaded.debug is True
            assert loaded.timeout == timedelta(milliseconds=500)
            assert loaded.legacy_key == "legacy-v2"
            assert loaded.summary == "pg.local:5432"

            with pytest.raises(APIError) as exc_info:
                client.load(MissingVersionConfig)
            assert exc_info.value.code is YilyErrorCode.NOT_FOUND
            assert exc_info.value.status_code == 404
            assert exc_info.value.api_code == "VARIABLE_VERSION_NOT_FOUND"
