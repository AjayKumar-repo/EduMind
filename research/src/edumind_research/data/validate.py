"""Schema discovery and validation. Problems are counted and reported; records are never silently repaired."""
from __future__ import annotations

from collections import Counter
from typing import Iterable, Mapping

from .schemas import FieldSpec

TRUE_VALUES = {"1", "1.0", "true", "t", "yes", "correct"}
FALSE_VALUES = {"0", "0.0", "false", "f", "no", "incorrect"}


def discover_mapping(columns: Iterable[str], schema: tuple[FieldSpec, ...]) -> dict:
    """Map source column names to canonical fields by alias. Returns {'mapping', 'missing_required', 'missing_optional'}."""
    lower = {c.lower().strip(): c for c in columns}
    mapping, missing_required, missing_optional = {}, [], []
    for spec in schema:
        hit = next((lower[a] for a in spec.aliases if a in lower), None)
        if hit is not None:
            mapping[spec.name] = hit
        elif spec.required:
            missing_required.append(spec.name)
        else:
            missing_optional.append(spec.name)
    return {"mapping": mapping, "missing_required": missing_required, "missing_optional": missing_optional}


def to_binary(value) -> int | None:
    """1 or 0 for a recognisable correctness value, otherwise None (kept as missing, never guessed)."""
    if value is None:
        return None
    text = str(value).strip().lower()
    if text in TRUE_VALUES:
        return 1
    if text in FALSE_VALUES:
        return 0
    return None


def _missing(value) -> bool:
    return value is None or (isinstance(value, float) and value != value) or (isinstance(value, str) and not value.strip())


def validate_records(records: list[Mapping], schema: tuple[FieldSpec, ...], key_fields: tuple[str, ...] = ()) -> dict:
    """Count missing required fields, invalid values and duplicates. Input records use canonical field names."""
    report = {"n_records": len(records), "missing": Counter(), "invalid": Counter(), "duplicates": 0, "valid_records": 0}
    seen: set = set()
    for record in records:
        ok = True
        for spec in schema:
            value = record.get(spec.name)
            if _missing(value):
                if spec.required:
                    report["missing"][spec.name] += 1
                    ok = False
                continue
            if spec.kind == "binary" and to_binary(value) is None:
                report["invalid"][spec.name] += 1
                ok = False
            elif spec.kind == "bool" and not isinstance(value, bool):
                report["invalid"][spec.name] += 1
                ok = False
            elif spec.allowed and value not in spec.allowed:
                report["invalid"][spec.name] += 1
                ok = False
        if key_fields:
            key = tuple(record.get(k) for k in key_fields)
            if key in seen:
                report["duplicates"] += 1
            seen.add(key)
        report["valid_records"] += ok
    report["missing"], report["invalid"] = dict(report["missing"]), dict(report["invalid"])
    return report


def check_chronology(records: list[Mapping], user_field: str = "user_id", time_field: str = "timestamp") -> dict:
    """Per learner, count timestamps that go backwards in file order (a leakage risk for sequence models)."""
    last: dict = {}
    backwards = users_with_backwards = 0
    flagged: set = set()
    for record in records:
        user, time = record.get(user_field), record.get(time_field)
        if user is None or _missing(time):
            continue
        if user in last and time < last[user]:
            backwards += 1
            if user not in flagged:
                flagged.add(user)
                users_with_backwards += 1
        last[user] = time
    return {"backwards_steps": backwards, "users_affected": users_with_backwards}
