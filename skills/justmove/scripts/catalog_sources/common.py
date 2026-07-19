from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any


class CatalogError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise CatalogError("invalid_catalog", f"cannot read {path}: {exc}") from exc


def snapshot_id(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def count(values: list[Any]) -> dict[str, int]:
    return dict(sorted(Counter(str(value) for value in values).items()))


def text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return " ".join(text(item) for item in value)
    return ""


def terms(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or not all(isinstance(item, str) and item.strip() for item in value):
        raise CatalogError("invalid_input", "query must be a string or an array of non-empty strings")
    return [item.strip().casefold() for item in value]


def validate_filters(filters: Any, allowed: set[str]) -> dict[str, Any]:
    if filters is None:
        return {}
    if not isinstance(filters, dict):
        raise CatalogError("invalid_input", "source filters must be an object")
    unknown = set(filters) - allowed
    if unknown:
        raise CatalogError("unsupported_filter", f"unsupported filters: {', '.join(sorted(unknown))}")
    return filters


def filter_values(filters: dict[str, Any], key: str) -> set[str]:
    value = filters.get(key, [])
    if not isinstance(value, list) or not all(isinstance(item, str) and item for item in value):
        raise CatalogError("invalid_input", f"{key} filter must be an array of non-empty strings")
    return set(value)


def duration_bounds(filters: dict[str, Any], request: dict[str, Any]) -> tuple[float | None, float | None]:
    minimum = filters.get("min_duration_minutes", request.get("min_duration_minutes"))
    maximum = filters.get("max_duration_minutes", request.get("max_duration_minutes"))
    for name, value in (("min_duration_minutes", minimum), ("max_duration_minutes", maximum)):
        if value is not None and (not isinstance(value, (int, float)) or isinstance(value, bool) or value < 0):
            raise CatalogError("invalid_input", f"{name} must be a non-negative number")
    if minimum is not None and maximum is not None and minimum > maximum:
        raise CatalogError("invalid_input", "minimum duration cannot exceed maximum duration")
    return minimum, maximum
