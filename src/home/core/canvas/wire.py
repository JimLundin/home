from collections.abc import Mapping
from typing import Annotated, cast, get_args

from ordered import FrozenList
from pydantic import BaseModel, Field, GetCoreSchemaHandler, GetPydanticSchema
from pydantic_core import core_schema

U32_MAX = 2**32 - 1

U64_MAX = 2**64 - 1

type U32 = Annotated[int, Field(ge=0, le=U32_MAX)]

type U64 = Annotated[int, Field(ge=0, le=U64_MAX)]


def _listed_schema(
    listed: object, handler: GetCoreSchemaHandler
) -> core_schema.CoreSchema:
    (item,) = cast("tuple[object]", get_args(listed))
    return core_schema.no_info_after_validator_function(
        FrozenList,
        core_schema.tuple_schema(
            [handler.generate_schema(item)], variadic_item_index=0
        ),
    )


type Listed[T] = Annotated[FrozenList[T], GetPydanticSchema(_listed_schema)]


def lone_key(value: object) -> str | None:
    match value:
        case Mapping():
            match list(cast("Mapping[str, object]", value)):
                case [str() as only]:
                    return only
                case _:
                    return None
        case BaseModel():
            return next(iter(type(value).model_fields))
        case _:
            return None
