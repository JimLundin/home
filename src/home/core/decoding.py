import tomllib
from dataclasses import dataclass
from datetime import date, datetime, time
from functools import cache
lazy from collections.abc import Mapping, Sequence

from pydantic import TypeAdapter, ValidationError

type TomlValue = (
    bool
    | int
    | float
    | str
    | datetime
    | date
    | time
    | Sequence[TomlValue]
    | Mapping[str, TomlValue]
)


@dataclass(frozen=True, slots=True)
class Invalid:
    reason: str


@cache
def _adapter[T](schema: type[T]) -> TypeAdapter[T]:
    return TypeAdapter(schema)


def reason(error: ValidationError) -> str:
    return ", ".join(
        f"{'.'.join(map(str, detail.get('loc', ())))}: {detail.get('msg', '')}"
        for detail in error.errors(
            include_context=False, include_input=False, include_url=False
        )
    )


def validate[T](value: object, schema: type[T]) -> T | Invalid:
    try:
        return _adapter(schema).validate_python(value, strict=True)
    except ValidationError as error:
        return Invalid(reason(error))


def decode_toml[T](text: str, schema: type[T]) -> T | Invalid:
    try:
        contents: object = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        return Invalid(
            f"invalid TOML at line {error.lineno}, column {error.colno}"
        )
    return validate(contents, schema)


def decode_json[T](text: bytes, schema: type[T]) -> T | Invalid:
    try:
        return _adapter(schema).validate_json(text, strict=True)
    except ValidationError as error:
        return Invalid(reason(error))
