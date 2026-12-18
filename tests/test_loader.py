"""Unit tests for Var marker and dataclass inspection."""

from __future__ import annotations

from dataclasses import InitVar, dataclass, field, make_dataclass
from datetime import timedelta
from typing import Annotated, ClassVar

import pytest

import yily
from yily import Var, YilyError, YilyErrorCode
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
