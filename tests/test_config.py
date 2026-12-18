"""Tests for immutable Config dataclass and eager validation."""

import dataclasses
import time

import pytest

import yily
from yily import (
    Config,
    TransportRequest,
    TransportResponse,
    YilyError,
    YilyErrorCode,
)
from yily._config import DEFAULT_TIMEOUT
from yily._transport import send_request

VALID_BASE_URL = "https://yily.example.com"
VALID_ENV_ID = "ENV0123456789Ab"
VALID_TOKEN = "yily_" + "aB09_-" * 5 + "xy"  # 5 + 32 = 37 chars


class _SpyTransport:
    def __init__(self) -> None:
        self.called = False

    def send(self, request: TransportRequest) -> TransportResponse:
        self.called = True
        return TransportResponse(status_code=200, headers={}, body=b"{}")


def test_public_config_export() -> None:
    assert yily.Config is Config
    assert "Config" in yily.__all__


class TestConfigConstruction:
    def test_valid_defaults_and_normalization(self) -> None:
        cfg = Config(
            base_url="HTTPS://Yily.Example.Com/custom/",
            environment_id=VALID_ENV_ID,
            token=VALID_TOKEN,
        )
        assert cfg.base_url == "https://yily.example.com/custom"
        assert cfg.environment_id == VALID_ENV_ID
        assert cfg.token == VALID_TOKEN
        assert cfg.timeout == DEFAULT_TIMEOUT
        assert cfg.allow_insecure_http is False
        assert cfg.transport is None

    def test_normalization_is_idempotent(self) -> None:
        cfg1 = Config(
            base_url="HTTPS://YILY.EXAMPLE.COM:080/base/",
            environment_id=VALID_ENV_ID,
            token=VALID_TOKEN,
            timeout=10,
        )
        cfg2 = Config(
            base_url=cfg1.base_url,
            environment_id=cfg1.environment_id,
            token=cfg1.token,
            timeout=cfg1.timeout,
            allow_insecure_http=cfg1.allow_insecure_http,
            transport=cfg1.transport,
        )
        assert cfg1 == cfg2
        assert type(cfg1.timeout) is float

    def test_keyword_only_enforcement(self) -> None:
        with pytest.raises(TypeError):
            Config(VALID_BASE_URL, VALID_ENV_ID, VALID_TOKEN)  # type: ignore[call-arg]

    def test_immutability_and_slots(self) -> None:
        cfg = Config(
            base_url=VALID_BASE_URL,
            environment_id=VALID_ENV_ID,
            token=VALID_TOKEN,
        )
        with pytest.raises(dataclasses.FrozenInstanceError):
            cfg.base_url = "https://other.example.com"  # type: ignore[misc]
        assert not hasattr(cfg, "__dict__")

    def test_dataclasses_replace_revalidates_and_normalizes(self) -> None:
        cfg = Config(
            base_url=VALID_BASE_URL,
            environment_id=VALID_ENV_ID,
            token=VALID_TOKEN,
        )
        updated = dataclasses.replace(
            cfg,
            base_url="HTTP://yily.internal:8080/",
            allow_insecure_http=True,
            timeout=2.5,
        )
        assert updated.base_url == "http://yily.internal:8080"
        assert updated.allow_insecure_http is True
        assert updated.timeout == 2.5

        with pytest.raises(YilyError) as exc_info:
            dataclasses.replace(cfg, timeout=0)
        assert exc_info.value.code is YilyErrorCode.INVALID_TIMEOUT

    def test_token_excluded_from_repr_and_str(self) -> None:
        cfg = Config(
            base_url=VALID_BASE_URL,
            environment_id=VALID_ENV_ID,
            token=VALID_TOKEN,
        )
        assert VALID_TOKEN not in repr(cfg)
        assert VALID_TOKEN not in str(cfg)
        assert "token=" not in repr(cfg)

    def test_token_not_exposed_when_other_validation_fails(self) -> None:
        with pytest.raises(YilyError) as exc_info:
            Config(
                base_url=VALID_BASE_URL,
                environment_id=VALID_ENV_ID,
                token=VALID_TOKEN,
                timeout=0,
            )
        assert exc_info.value.code is YilyErrorCode.INVALID_TIMEOUT
        assert VALID_TOKEN not in exc_info.value.message
        assert VALID_TOKEN not in str(exc_info.value)


class TestTokenValidation:
    @pytest.mark.parametrize("bad_token", ["", None])
    def test_missing_token(self, bad_token: object) -> None:
        with pytest.raises(YilyError) as exc_info:
            Config(
                base_url=VALID_BASE_URL,
                environment_id=VALID_ENV_ID,
                token=bad_token,  # type: ignore[arg-type]
            )
        assert exc_info.value.code is YilyErrorCode.MISSING_TOKEN

    @pytest.mark.parametrize(
        "bad_token",
        [
            "yily_",
            "yily_" + "a" * 31,  # too short (36 chars)
            "yily_" + "a" * 33,  # too long (38 chars)
            "YILY_" + "a" * 32,  # wrong prefix case
            "other_" + "a" * 32,
            f" {VALID_TOKEN}",  # leading whitespace not trimmed
            f"{VALID_TOKEN} ",  # trailing whitespace not trimmed
            f"{VALID_TOKEN}\n",  # trailing newline rejected
            "yily_" + "a" * 31 + "+",  # '+' is not Base64URL
            "yily_" + "a" * 31 + "/",  # '/' is not Base64URL
            "yily_" + "a" * 31 + "=",  # '=' padding not allowed
            "yily_" + "a" * 31 + "é",  # non-ASCII
            12345,
        ],
    )
    def test_invalid_token_never_leaks_value(self, bad_token: object) -> None:
        with pytest.raises(YilyError) as exc_info:
            Config(
                base_url=VALID_BASE_URL,
                environment_id=VALID_ENV_ID,
                token=bad_token,  # type: ignore[arg-type]
            )
        assert exc_info.value.code is YilyErrorCode.INVALID_TOKEN
        if isinstance(bad_token, str) and len(bad_token) > 5:
            assert bad_token not in exc_info.value.message
            assert bad_token not in str(exc_info.value)


class TestEnvironmentIDValidation:
    @pytest.mark.parametrize("bad_env_id", ["", None])
    def test_missing_environment_id(self, bad_env_id: object) -> None:
        with pytest.raises(YilyError) as exc_info:
            Config(
                base_url=VALID_BASE_URL,
                environment_id=bad_env_id,  # type: ignore[arg-type]
                token=VALID_TOKEN,
            )
        assert exc_info.value.code is YilyErrorCode.MISSING_ENVIRONMENT_ID

    @pytest.mark.parametrize(
        "bad_env_id",
        [
            "ENV",
            "ENV" + "a" * 11,  # too short (14 chars)
            "ENV" + "a" * 13,  # too long (16 chars)
            "env" + "a" * 12,  # lowercase prefix
            "PRJ" + "a" * 12,  # wrong prefix
            "ENV" + "a" * 11 + "_",  # '_' is not Base62
            "ENV" + "a" * 11 + "-",  # '-' is not Base62
            f" {VALID_ENV_ID}",
            f"{VALID_ENV_ID}\n",
            "ENV" + "a" * 11 + "é",
            123,
        ],
    )
    def test_invalid_environment_id(self, bad_env_id: object) -> None:
        with pytest.raises(YilyError) as exc_info:
            Config(
                base_url=VALID_BASE_URL,
                environment_id=bad_env_id,  # type: ignore[arg-type]
                token=VALID_TOKEN,
            )
        assert exc_info.value.code is YilyErrorCode.INVALID_ENVIRONMENT_ID


class TestTimeoutAndBooleanValidation:
    @pytest.mark.parametrize("valid_timeout", [0.001, 1, 5.0, 30.5])
    def test_valid_timeouts(self, valid_timeout: float) -> None:
        cfg = Config(
            base_url=VALID_BASE_URL,
            environment_id=VALID_ENV_ID,
            token=VALID_TOKEN,
            timeout=valid_timeout,
        )
        assert cfg.timeout == float(valid_timeout)

    @pytest.mark.parametrize(
        "bad_timeout",
        [
            0,
            0.0,
            -1,
            -0.001,
            float("nan"),
            float("inf"),
            float("-inf"),
            10**400,
            True,
            False,
            None,
            "5.0",
        ],
    )
    def test_invalid_timeouts(self, bad_timeout: object) -> None:
        with pytest.raises(YilyError) as exc_info:
            Config(
                base_url=VALID_BASE_URL,
                environment_id=VALID_ENV_ID,
                token=VALID_TOKEN,
                timeout=bad_timeout,  # type: ignore[arg-type]
            )
        assert exc_info.value.code is YilyErrorCode.INVALID_TIMEOUT

    @pytest.mark.parametrize("bad_flag", ["true", "false", 1, 0, None, []])
    def test_strict_allow_insecure_http_bool(self, bad_flag: object) -> None:
        with pytest.raises(YilyError) as exc_info:
            Config(
                base_url=VALID_BASE_URL,
                environment_id=VALID_ENV_ID,
                token=VALID_TOKEN,
                allow_insecure_http=bad_flag,  # type: ignore[arg-type]
            )
        assert exc_info.value.code is YilyErrorCode.INVALID_BASE_URL


class TestTransportAndURLBeforeTransport:
    def test_custom_transport_accepted(self) -> None:
        spy = _SpyTransport()
        cfg = Config(
            base_url=VALID_BASE_URL,
            environment_id=VALID_ENV_ID,
            token=VALID_TOKEN,
            transport=spy,
        )
        assert cfg.transport is spy
        assert not spy.called

    @pytest.mark.parametrize("bad_transport", [object(), 123, "transport"])
    def test_invalid_transport_rejected(self, bad_transport: object) -> None:
        with pytest.raises(YilyError) as exc_info:
            Config(
                base_url=VALID_BASE_URL,
                environment_id=VALID_ENV_ID,
                token=VALID_TOKEN,
                transport=bad_transport,  # type: ignore[arg-type]
            )
        assert exc_info.value.code is YilyErrorCode.INVALID_TRANSPORT

    def test_invalid_url_rejected_before_transport_is_ever_called(self) -> None:
        spy = _SpyTransport()
        with pytest.raises(YilyError) as exc_info:
            Config(
                base_url="http://yily.example.com",
                environment_id=VALID_ENV_ID,
                token=VALID_TOKEN,
                transport=spy,
            )
        assert exc_info.value.code is YilyErrorCode.INVALID_BASE_URL
        assert not spy.called

        # Also verify send_request rejects an invalid URL before invoking transport.
        bad_req = TransportRequest(
            method="GET",
            url="http://yily.example.com/api/v1/test",
            deadline=time.monotonic() + 5.0,
        )
        with pytest.raises(YilyError) as req_exc:
            send_request(spy, bad_req)
        assert req_exc.value.code is YilyErrorCode.INVALID_BASE_URL
        assert not spy.called
