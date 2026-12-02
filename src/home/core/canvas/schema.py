from collections.abc import Mapping
from typing import cast

DRAFT = "https://json-schema.org/draft/2020-12/schema"

SCALARS = ("Step", "U32", "U64")

ALTERNATIVES = ("Block", "Bar")


def _inlined(name: str) -> bool:
    return (
        name in SCALARS
        or name.startswith("Listed_")
        or (name.endswith(("Block", "Bar")) and name not in ALTERNATIVES)
    )


def _object(value: object) -> Mapping[str, object] | None:
    return (
        cast("Mapping[str, object]", value)
        if isinstance(value, Mapping)
        else None
    )


def _array(value: object) -> list[object] | None:
    return cast("list[object]", value) if isinstance(value, list) else None


def _resolved(node: object, defs: Mapping[str, object]) -> object:
    entries = _object(node)
    if entries is not None:
        return _resolved_object(entries, defs)
    items = _array(node)
    if items is not None:
        return [_resolved(item, defs) for item in items]
    return node


def _resolved_object(
    entries: Mapping[str, object], defs: Mapping[str, object]
) -> object:
    reference = entries.get("$ref")
    if isinstance(reference, str):
        *_, name = reference.rpartition("/")
        if _inlined(name):
            return _resolved(defs.get(name), defs)
    properties = _object(entries.get("properties"))
    rest = _resolved_entries(
        {key: value for key, value in entries.items() if key != "properties"},
        defs,
    )
    return (
        {
            **rest,
            "properties": {
                key: _resolved(value, defs) for key, value in properties.items()
            },
        }
        if properties is not None
        else rest
    )


def _resolved_entries(
    entries: Mapping[str, object], defs: Mapping[str, object]
) -> dict[str, object]:
    return {
        key: _resolved(value, defs)
        for key, value in entries.items()
        if not (key == "title" and isinstance(value, str))
    }


def _alternatives(name: str, node: object) -> object:
    entries = _object(node) or {}
    if name in ALTERNATIVES and "anyOf" in entries:
        return {
            **{key: value for key, value in entries.items() if key != "anyOf"},
            "oneOf": entries.get("anyOf"),
        }
    return node


def schemars_like(schema: Mapping[str, object]) -> dict[str, object]:
    known = _object(schema.get("$defs")) or {}
    kept = {
        name: _alternatives(name, node)
        for name, node in known.items()
        if not _inlined(name)
    }
    body = {key: value for key, value in schema.items() if key != "$defs"}
    return {
        "$schema": DRAFT,
        **_resolved_entries(body, known),
        "$defs": {name: _resolved(node, known) for name, node in kept.items()},
    }
