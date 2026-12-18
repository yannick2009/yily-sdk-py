"""Declarative mapping marker and dataclass inspection for typed loading."""

from __future__ import annotations

import datetime
from dataclasses import MISSING, InitVar, dataclass, field, fields, is_dataclass
from typing import Annotated, Any, get_args, get_origin, get_type_hints

from ._conversions import MAX_INT64
from ._errors import YilyError, YilyErrorCode
from ._utils import normalize_variable_name

_SUPPORTED_TYPES: frozenset[type[Any]] = frozenset(
    {str, int, float, bool, datetime.timedelta}
)


@dataclass(frozen=True, slots=True)
class Var:
    """Declarative marker mapping a dataclass field to a Yily variable."""

    name: str
    version: int | None = field(default=None, kw_only=True)


@dataclass(frozen=True, slots=True)
class FieldSpec:
    """Validated mapping specification for a single dataclass field."""

    field_name: str
    variable_name: str
    version: int
    target_type: type[Any]


def _unwrap_annotated(hint: Any) -> tuple[Any, list[Var]]:
    markers: list[Var] = []
    current = hint
    while get_origin(current) is Annotated:
        args = get_args(current)
        current = args[0]
        markers.extend(meta for meta in args[1:] if isinstance(meta, Var))
    return current, markers


def _is_init_var(hint: Any) -> bool:
    base, _ = _unwrap_annotated(hint)
    return base is InitVar or isinstance(base, InitVar)


def _validate_var_version(version: object) -> int:
    if (
        not isinstance(version, int)
        or isinstance(version, bool)
        or not 1 <= version <= MAX_INT64
    ):
        raise YilyError(
            YilyErrorCode.INVALID_VERSION,
            "yily: variable version must be an integer between 1 and 2^63 - 1",
        )
    return version


def inspect_dataclass(target: object) -> tuple[FieldSpec, ...]:
    """Inspect and validate a dataclass type before any network call."""
    if not isinstance(target, type) or not is_dataclass(target):
        raise YilyError(
            YilyErrorCode.INVALID_FIELD,
            "yily: load target must be a dataclass type",
        )

    try:
        hints = get_type_hints(target, include_extras=True)
    except Exception:
        raise YilyError(
            YilyErrorCode.INVALID_FIELD,
            "yily: failed to resolve type annotations on target dataclass",
        ) from None

    for hint in hints.values():
        if _is_init_var(hint):
            raise YilyError(
                YilyErrorCode.INVALID_FIELD,
                "yily: InitVar fields are not supported by load()",
            )

    specs: list[FieldSpec] = []
    seen_versions: dict[str, int] = {}

    for dc_field in fields(target):
        if dc_field.name not in hints:
            raise YilyError(
                YilyErrorCode.INVALID_FIELD,
                f'yily: missing type annotation for field "{dc_field.name}"',
            )

        base_type, var_markers = _unwrap_annotated(hints[dc_field.name])
        if len(var_markers) > 1:
            raise YilyError(
                YilyErrorCode.INVALID_FIELD,
                f'yily: field "{dc_field.name}" defines multiple Var markers',
            )

        if not var_markers:
            if (
                dc_field.init
                and dc_field.default is MISSING
                and dc_field.default_factory is MISSING
            ):
                raise YilyError(
                    YilyErrorCode.INVALID_FIELD,
                    f'yily: unmapped field "{dc_field.name}" must have a default value',
                )
            continue

        if not dc_field.init:
            raise YilyError(
                YilyErrorCode.INVALID_FIELD,
                f'yily: mapped field "{dc_field.name}" cannot use init=False',
            )

        var = var_markers[0]
        variable_name = normalize_variable_name(var.name)
        version = 0 if var.version is None else _validate_var_version(var.version)

        if not isinstance(base_type, type) or base_type not in _SUPPORTED_TYPES:
            raise YilyError(
                YilyErrorCode.UNSUPPORTED_TYPE,
                f'yily: unsupported field type for variable "{variable_name}"',
            )

        existing = seen_versions.get(variable_name)
        if existing is not None and existing != version:
            raise YilyError(
                YilyErrorCode.CONFLICTING_VARIABLE_VERSION,
                f'yily: conflicting versions requested for variable "{variable_name}"',
            )
        seen_versions[variable_name] = version

        specs.append(
            FieldSpec(
                field_name=dc_field.name,
                variable_name=variable_name,
                version=version,
                target_type=base_type,
            )
        )

    return tuple(specs)
