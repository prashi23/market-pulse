"""The query spec: the ONLY thing the model is allowed to produce.

The model never writes SQL. It fills in this small, validated structure, and our own
compiler turns it into parameterised SQL over a fixed, read-only view. That makes SQL
injection and runaway queries impossible by construction, not by hoping the model behaves.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from ..universe import SECTORS


@dataclass(frozen=True)
class FieldInfo:
    kind: Literal["number", "text"]
    description: str


FIELDS: dict[str, FieldInfo] = {
    "symbol": FieldInfo("text", "Ticker symbol"),
    "name": FieldInfo("text", "Company name"),
    "sector": FieldInfo("text", f"One of: {', '.join(SECTORS)}"),
    "price": FieldInfo("number", "Latest price, USD"),
    "market_cap_b": FieldInfo("number", "Market capitalisation in billions of USD"),
    "pe_ratio": FieldInfo("number", "Price / trailing EPS. NULL when earnings are negative"),
    "dividend_yield_pct": FieldInfo("number", "Annual dividend / price, percent"),
    "change_1d_pct": FieldInfo("number", "Price change over 1 trading day, percent"),
    "change_5d_pct": FieldInfo("number", "Price change over 5 trading days (one week), percent"),
    "change_30d_pct": FieldInfo("number", "Price change over about 30 days (21 trading days), percent"),
}

NUMBER_OPS = (">", ">=", "<", "<=", "=", "!=")
TEXT_OPS = ("=", "!=", "in")
MAX_LIMIT = 100
MAX_FILTERS = 10

FieldName = Literal[tuple(FIELDS)]  # type: ignore[valid-type]
Op = Literal[">", ">=", "<", "<=", "=", "!=", "in"]


class Filter(BaseModel):
    field: FieldName
    op: Op
    number: float | None = None
    text: list[str] | None = None

    @model_validator(mode="after")
    def check_types(self) -> Filter:
        info = FIELDS[self.field]
        if info.kind == "number":
            if self.op not in NUMBER_OPS:
                raise ValueError(f"op {self.op!r} not allowed on numeric field {self.field}")
            if self.number is None:
                raise ValueError(f"{self.field} needs a number")
        else:
            if self.op not in TEXT_OPS:
                raise ValueError(f"op {self.op!r} not allowed on text field {self.field}")
            if not self.text:
                raise ValueError(f"{self.field} needs text values")
            if self.op != "in" and len(self.text) != 1:
                raise ValueError(f"op {self.op!r} takes exactly one value")
            if self.field == "sector":
                bad = [v for v in self.text if v not in SECTORS]
                if bad:
                    raise ValueError(f"unknown sector(s): {bad}")
        return self


class Sort(BaseModel):
    field: FieldName
    direction: Literal["asc", "desc"]


class QuerySpec(BaseModel):
    filters: list[Filter] = Field(default_factory=list, max_length=MAX_FILTERS)
    sort: Sort | None = None
    limit: int = Field(default=20, ge=1, le=MAX_LIMIT)
    explanation: str = ""
    unsupported_reason: str | None = None


def json_schema() -> dict:
    """Schema sent to the model as a structured-output format."""
    field_enum = list(FIELDS)
    filter_schema = {
        "type": "object",
        "properties": {
            "field": {"type": "string", "enum": field_enum},
            "op": {"type": "string", "enum": list(Op.__args__)},
            "number": {"type": ["number", "null"]},
            "text": {"type": ["array", "null"], "items": {"type": "string"}},
        },
        "required": ["field", "op", "number", "text"],
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {
            "filters": {"type": "array", "items": filter_schema},
            "sort": {
                "anyOf": [
                    {"type": "null"},
                    {
                        "type": "object",
                        "properties": {
                            "field": {"type": "string", "enum": field_enum},
                            "direction": {"type": "string", "enum": ["asc", "desc"]},
                        },
                        "required": ["field", "direction"],
                        "additionalProperties": False,
                    },
                ]
            },
            "limit": {"type": "integer"},
            "explanation": {"type": "string"},
            "unsupported_reason": {"type": ["string", "null"]},
        },
        "required": ["filters", "sort", "limit", "explanation", "unsupported_reason"],
        "additionalProperties": False,
    }
