from __future__ import annotations

from pathlib import Path
from typing import Any

from .common import CatalogError, count, duration_bounds, filter_values, load_json, snapshot_id, terms, text, validate_filters


class OppoHealthSource:
    id = "oppo_health"
    item_types = ["session"]
    hierarchical = False
    filters = ["category", "duration", "difficulty"]

    def __init__(self, path: Path):
        self.path = path

    def _data(self) -> tuple[dict[str, Any], list[dict[str, Any]], str]:
        data = load_json(self.path)
        if not isinstance(data, dict) or not isinstance(data.get("courses"), list):
            raise CatalogError("invalid_catalog", "OPPO catalog must contain a courses array")
        return data, data["courses"], snapshot_id(self.path)

    def describe(self) -> dict[str, Any]:
        return {"id": self.id, "item_types": self.item_types, "hierarchical": False, "filters": self.filters}

    def overview(self) -> dict[str, Any]:
        data, courses, snap = self._data()
        durations = [course["duration_minutes"] for course in courses]
        return {
            "source": self.id,
            "snapshot_id": snap,
            "captured_at": data.get("snapshot", {}).get("captured_at"),
            "total": len(courses),
            "item_types": {"session": len(courses)},
            "categories": count([course.get("category") for course in courses]),
            "difficulties": count([course.get("intensity_label") for course in courses]),
            "duration_minutes": {"minimum": min(durations), "maximum": max(durations)},
            "data_quality": {
                "difficulty_error": sum(course.get("intensity_label") == "error" for course in courses),
                "missing_course_type": sum(not course.get("course_type") for course in courses),
                "missing_preparation": sum(not course.get("preparation") for course in courses),
            },
        }

    def _envelope(self, course: dict[str, Any], snap: str) -> dict[str, Any]:
        tags = list(dict.fromkeys([course.get("category", ""), *course.get("course_type", [])]))
        return {
            "ref": {"source": self.id, "snapshot_id": snap, "item_type": "session", "item_id": course["id"]},
            "title": course["title"],
            "item_type": "session",
            "summary": course.get("description", "")[:180],
            "duration_minutes": course.get("duration_minutes"),
            "difficulty": course.get("intensity_label"),
            "tags": [tag for tag in tags if tag],
            "parent_ref": None,
            "position": None,
            "source_fields": {
                "category": course.get("category"),
                "calories_kcal": course.get("calories_kcal"),
                "course_type": course.get("course_type", []),
                "preparation": course.get("preparation", []),
                "source_locator": course.get("source_locator"),
            },
            # ponytail: unknown metadata stays unselectable until an explicit verified mapping exists.
            "standard_fields": {"modality": "unknown", "muscle_groups": [], "equipment": []},
        }

    def search(self, request: dict[str, Any], filters: Any, limit: int) -> tuple[int, list[dict[str, Any]]]:
        filters = validate_filters(filters, {"category", "difficulty", "min_duration_minutes", "max_duration_minutes"})
        _, courses, snap = self._data()
        wanted = terms(request.get("query"))
        categories = filter_values(filters, "category")
        difficulties = filter_values(filters, "difficulty")
        minimum, maximum = duration_bounds(filters, request)
        ranked: list[tuple[int, int, str, dict[str, Any]]] = []
        for course in courses:
            if categories and course.get("category") not in categories:
                continue
            if difficulties and course.get("intensity_label") not in difficulties:
                continue
            duration = course.get("duration_minutes")
            if (minimum is not None and duration < minimum) or (maximum is not None and duration > maximum):
                continue
            weighted = [
                (10, course.get("title")), (6, course.get("category")), (5, course.get("course_type")),
                (4, course.get("preparation")), (3, course.get("description")), (2, course.get("audience")),
                (2, course.get("highlights")), (1, course.get("body_response")),
            ]
            fields = [(weight, text(value).casefold()) for weight, value in weighted]
            if wanted and not all(any(term in value for _, value in fields) for term in wanted):
                continue
            score = sum(weight for term in wanted for weight, value in fields if term in value)
            ranked.append((-score, duration, course["id"], course))
        ranked.sort(key=lambda item: item[:3])
        return len(ranked), [self._envelope(item[3], snap) for item in ranked[:limit]]

    def get(self, ref: dict[str, Any]) -> dict[str, Any]:
        _, courses, snap = self._data()
        if ref.get("snapshot_id") != snap or ref.get("item_type") != "session":
            raise CatalogError("unknown_ref", "OPPO reference does not match the current snapshot")
        course = next((course for course in courses if course.get("id") == ref.get("item_id")), None)
        if course is None:
            raise CatalogError("unknown_ref", f"unknown OPPO item: {ref.get('item_id')}")
        return {**self._envelope(course, snap), "native": course}
