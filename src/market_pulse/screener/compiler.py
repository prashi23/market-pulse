"""Compile a validated QuerySpec into parameterised SQL over the `screener` view."""

from __future__ import annotations

from typing import Any

from .spec import FIELDS, QuerySpec

COLUMNS = ", ".join(FIELDS)


def compile_spec(spec: QuerySpec) -> tuple[str, list[Any]]:
    where: list[str] = []
    params: list[Any] = []
    for f in spec.filters:
        col = f.field
        assert col in FIELDS  # validated already; identifiers only ever come from FIELDS
        if f.op == "in":
            where.append(f"{col} IN ({', '.join('?' for _ in f.text or [])})")
            params.extend(f.text or [])
        elif FIELDS[col].kind == "number":
            where.append(f"{col} {f.op} ?")
            params.append(f.number)
        else:
            # case-insensitive match for text equality
            where.append(f"lower({col}) {f.op} lower(?)")
            params.append((f.text or [""])[0])

    sql = f"SELECT {COLUMNS} FROM screener"
    if where:
        sql += " WHERE " + " AND ".join(where)
    if spec.sort:
        sql += f" ORDER BY {spec.sort.field} {spec.sort.direction.upper()} NULLS LAST"
    sql += f" LIMIT {int(spec.limit)}"
    return sql, params
