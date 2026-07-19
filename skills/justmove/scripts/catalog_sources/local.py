from __future__ import annotations

from pathlib import Path
from typing import Any

from .common import CatalogError, count, duration_bounds, filter_values, load_json, snapshot_id, terms, text, validate_filters


class LocalSource:
    id = "local"
    item_types = ["routine"]
    hierarchical = False
    filters = ["modality", "duration", "difficulty", "location", "equipment"]

    def __init__(self, path: Path):
        self.path = path

    def _data(self) -> tuple[list[dict[str, Any]], str]:
        courses = load_json(self.path)
        if not isinstance(courses, list):
            raise CatalogError("invalid_catalog", "local catalog must be an array")
        return courses, snapshot_id(self.path)

    def describe(self) -> dict[str, Any]:
        return {"id": self.id, "item_types": self.item_types, "hierarchical": False, "filters": self.filters}

    def overview(self) -> dict[str, Any]:
        courses, snap = self._data()
        durations = [course["duration_minutes"] for course in courses]
        return {
            "source": self.id, "snapshot_id": snap, "total": len(courses), "item_types": {"routine": len(courses)},
            "modalities": count([course.get("modality") for course in courses]),
            "difficulties": count([course.get("intensity") for course in courses]),
            "duration_minutes": {"minimum": min(durations), "maximum": max(durations)},
        }

    def _envelope(self, course: dict[str, Any], snap: str) -> dict[str, Any]:
        content = " ".join(text(block.get("content")) for block in course.get("blocks", []))
        return {
            "ref": {"source": self.id, "snapshot_id": snap, "item_type": "routine", "item_id": course["id"]},
            "title": course["title"], "item_type": "routine", "summary": content[:180],
            "duration_minutes": course.get("duration_minutes"), "difficulty": course.get("intensity"),
            "tags": list(dict.fromkeys([course.get("modality", ""), *course.get("muscle_groups", [])])),
            "parent_ref": None, "position": None,
            "source_fields": {"modality": course.get("modality"), "equipment": course.get("equipment", []), "locations": course.get("locations", [])},
            "standard_fields": {"modality": course.get("modality"), "muscle_groups": course.get("muscle_groups", []), "equipment": course.get("equipment", [])},
        }

    def search(self, request: dict[str, Any], filters: Any, limit: int) -> tuple[int, list[dict[str, Any]]]:
        filters = validate_filters(filters, {"modality", "difficulty", "location", "equipment", "min_duration_minutes", "max_duration_minutes"})
        courses, snap = self._data()
        wanted = terms(request.get("query"))
        modalities = filter_values(filters, "modality"); difficulties = filter_values(filters, "difficulty")
        locations = filter_values(filters, "location"); equipment = filter_values(filters, "equipment")
        minimum, maximum = duration_bounds(filters, request)
        ranked = []
        for course in courses:
            duration = course["duration_minutes"]
            if (modalities and course.get("modality") not in modalities) or (difficulties and course.get("intensity") not in difficulties):
                continue
            if locations and not locations.intersection(course.get("locations", [])):
                continue
            if equipment and not equipment.issubset(set(course.get("equipment", []))):
                continue
            if (minimum is not None and duration < minimum) or (maximum is not None and duration > maximum):
                continue
            blocks = " ".join(text(block.get("content")) for block in course.get("blocks", []))
            fields = [(10, course["title"].casefold()), (6, course.get("modality", "")), (5, blocks.casefold()), (4, text(course.get("equipment")).casefold()), (3, text(course.get("muscle_groups")).casefold())]
            if wanted and not all(any(term in value for _, value in fields) for term in wanted):
                continue
            score = sum(weight for term in wanted for weight, value in fields if term in value)
            ranked.append((-score, duration, course["id"], course))
        ranked.sort(key=lambda item: item[:3])
        return len(ranked), [self._envelope(item[3], snap) for item in ranked[:limit]]

    def get(self, ref: dict[str, Any]) -> dict[str, Any]:
        courses, snap = self._data()
        if ref.get("snapshot_id") != snap or ref.get("item_type") != "routine":
            raise CatalogError("unknown_ref", "local reference does not match the current snapshot")
        course = next((course for course in courses if course.get("id") == ref.get("item_id")), None)
        if course is None:
            raise CatalogError("unknown_ref", f"unknown local item: {ref.get('item_id')}")
        return {**self._envelope(course, snap), "native": course}
