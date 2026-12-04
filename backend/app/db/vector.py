"""A minimal SQLAlchemy column type for PostgreSQL's pgvector `vector(n)`.

Vectors travel as text such as "[0.1,0.2]", which pgvector reads and writes. Writing our own
tiny type (instead of the pgvector Python package) keeps the exact behaviour in code we can test.
"""

import math
from collections.abc import Sequence
from typing import Any

from sqlalchemy.dialects.postgresql.base import ischema_names
from sqlalchemy.types import UserDefinedType


def to_db(value: Sequence[float] | None, dimensions: int) -> str | None:
    """The text form pgvector reads. Refuses anything that is not exactly `dimensions` real numbers."""
    if value is None:
        return None
    if len(value) != dimensions:
        raise ValueError(f"A vector must have exactly {dimensions} numbers.")
    parts: list[str] = []
    for number in value:
        if isinstance(number, bool) or not isinstance(number, int | float):
            raise TypeError("A vector may only contain numbers.")
        if not math.isfinite(number):
            raise ValueError("A vector may not contain NaN or infinity.")
        parts.append(repr(float(number)))
    return "[" + ",".join(parts) + "]"


def from_db(value: Any) -> list[float] | None:
    """Read the text form back into a list of numbers."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise TypeError("Unexpected vector value from the database.")
    text = value.strip()
    if not (text.startswith("[") and text.endswith("]")):
        raise ValueError("Unreadable vector value from the database.")
    inner = text[1:-1].strip()
    if not inner:
        return []
    try:
        return [float(part) for part in inner.split(",")]
    except ValueError:
        raise ValueError("Unreadable vector value from the database.") from None


class Vector(UserDefinedType):
    cache_ok = True

    def __init__(self, dimensions: int | str) -> None:
        if isinstance(dimensions, str):
            dimensions = int(dimensions)
        if dimensions < 1:
            raise ValueError("A vector needs at least one dimension.")
        self.dimensions = dimensions

    def get_col_spec(self, **kw: Any) -> str:
        return f"vector({self.dimensions})"

    def bind_processor(self, dialect: Any) -> Any:
        def process(value: Sequence[float] | None) -> str | None:
            return to_db(value, self.dimensions)

        return process


    def result_processor(self, dialect: Any, coltype: Any) -> Any:
        def process(value: Any) -> list[float] | None:
            return from_db(value)

        return process


ischema_names["vector"] = Vector