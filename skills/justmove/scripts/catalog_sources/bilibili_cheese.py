from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from .common import CatalogError, count, duration_bounds, filter_values, load_json, snapshot_id, terms, text, validate_filters


TARGET_TERMS = {
    "下腹": "lower_abs", "上腹": "upper_abs", "侧腹": "obliques", "深层腹肌": "deep_core",
    "鲨鱼线": "serratus", "腹": "abs", "收腰": "waist", "腰": "waist", "背": "back",
    "胸": "chest", "肩": "shoulders", "手臂": "arms", "上肢": "upper_body",
    "腿": "legs", "下肢": "lower_body", "全身": "full_body", "体态": "posture",
}
FOCUS_TERMS = {
    "唤醒": "activation", "燃脂": "fat_loss", "脂肪": "fat_loss", "爆燃": "fat_loss",
    "狂燃": "fat_loss", "轻燃": "fat_loss", "超燃": "fat_loss", "点爆": "fat_loss",
    "碾碎": "fat_loss", "榨干": "fat_loss", "狂甩": "fat_loss", "甩掉": "fat_loss",
    "消灭": "fat_loss", "赘肉": "fat_loss", "肚腩": "fat_loss", "塑形": "shaping",
    "雕刻": "shaping", "显形": "shaping", "显现": "shaping", "凸显": "shaping",
    "线条": "shaping", "轮廓": "shaping", "块状": "shaping", "强化": "strength_focus",
    "强效": "strength_focus", "强胸": "strength_focus", "重任": "strength_focus",
    "突击": "strength_focus", "深虐": "strength_focus", "暴虐": "strength_focus",
    "刺激": "strength_focus", "耐力": "endurance", "体态": "posture", "拉伸": "stretching",
}
REFERENCE_KINDS = {
    1: "course_overview", 3: "equipment_guide", 4: "progress_tracking",
    5: "nutrition_theory", 6: "nutrition_plan", 7: "discomfort_guide",
}


def title_labels(title: str, vocabulary: dict[str, str]) -> tuple[list[str], list[str]]:
    matched = [term for term in vocabulary if term in title]
    return list(dict.fromkeys(vocabulary[term] for term in matched)), matched


def episode_classification(index: int, title: str) -> dict[str, Any]:
    if index in REFERENCE_KINDS:
        return {"item_type": "reference", "reference_kind": REFERENCE_KINDS[index], "review_status": "metadata_only"}
    if index == 37:
        return {
            "item_type": "session", "modality": "recovery", "equipment": ["foam_roller"],
            "known_required_equipment": ["foam_roller"],
            "review_status": "title_only", "title_target_areas": ["full_body"],
            "title_training_focus": [], "title_matches": {"target_areas": ["全身"], "training_focus": []},
        }
    if index == 2:
        level, position = "beginner", 1
    elif 8 <= index <= 36:
        level, position = "beginner", index - 6
    elif 38 <= index <= 67:
        level, position = "intermediate", index - 37
    elif 68 <= index <= 97:
        level, position = "advanced", index - 67
    else:
        raise CatalogError("invalid_catalog", f"unexpected Bilibili episode index: {index}")
    lesson_title = title.split("-", 1)[-1]
    areas, area_terms = title_labels(lesson_title, TARGET_TERMS)
    focuses, focus_terms = title_labels(lesson_title, FOCUS_TERMS)
    return {
        "item_type": "session", "program_level": level, "level_position": position,
        "title_target_areas": areas, "title_training_focus": focuses,
        "title_matches": {"target_areas": area_terms, "training_focus": focus_terms},
        "review_status": "title_only", "modality_mix": None, "exercise_list": None,
        "blocks": None, "equipment": None, "actual_intensity": None, "risk_tags": None,
    }


class BilibiliCheeseSource:
    id = "bilibili_cheese"
    item_types = ["series", "session", "reference"]
    hierarchical = True
    filters = ["item_type", "program_level", "title_target_area", "title_training_focus", "duration"]

    def __init__(self, path: Path):
        self.path = path

    def _data(self) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]], str]:
        data = load_json(self.path)
        series_list = data.get("series") if isinstance(data, dict) else None
        if (not isinstance(series_list, list) or len(series_list) != 1 or not isinstance(series_list[0], dict)
                or not isinstance(series_list[0].get("episodes"), list)):
            raise CatalogError("invalid_catalog", "Bilibili Cheese catalog must contain one series with episodes")
        series = series_list[0]
        episodes = [{**episode, **episode_classification(episode["index"], episode["title"])} for episode in series["episodes"]]
        return data, series, episodes, snapshot_id(self.path)

    def describe(self) -> dict[str, Any]:
        return {"id": self.id, "item_types": self.item_types, "hierarchical": True, "filters": self.filters}

    def overview(self) -> dict[str, Any]:
        data, _, episodes, snap = self._data()
        sessions = [episode for episode in episodes if episode["item_type"] == "session"]
        return {
            "source": self.id, "snapshot_id": snap, "captured_at": data.get("snapshot", {}).get("captured_at"),
            "total": len(episodes) + 1, "item_types": count(["series", *(episode["item_type"] for episode in episodes)]),
            "program_levels": count([episode.get("program_level") for episode in sessions if episode.get("program_level")]),
            "duration_minutes": {
                "minimum": min(math.ceil(episode["duration_seconds"] / 60) for episode in sessions),
                "maximum": max(math.ceil(episode["duration_seconds"] / 60) for episode in sessions),
            },
            "data_quality": {"review_status": "title_only", "unknown_per_session": [
                "modality_mix", "exercise_list", "blocks", "equipment", "actual_intensity", "risk_tags",
            ]},
        }

    @staticmethod
    def _series_id(series: dict[str, Any]) -> str:
        return f"bilibili-cheese:series:{series['season_id']}"

    @staticmethod
    def _episode_id(episode: dict[str, Any]) -> str:
        return f"bilibili-cheese:episode:{episode['ep_id']}"

    def _series_envelope(self, series: dict[str, Any], snap: str) -> dict[str, Any]:
        item_id = self._series_id(series)
        return {
            "ref": {"source": self.id, "snapshot_id": snap, "item_type": "series", "item_id": item_id},
            "title": series["title"], "item_type": "series", "summary": series.get("description", "")[:180],
            "duration_minutes": None, "difficulty": None, "tags": ["腹肌", "减脂", "塑形"],
            "parent_ref": None, "position": None,
            "source_fields": {"author": series.get("author"), "episode_count": len(series["episodes"]),
                              "equipment_scope": series.get("equipment_scope", []), "source_url": series.get("source_url")},
        }

    def _episode_envelope(self, series: dict[str, Any], episode: dict[str, Any], snap: str) -> dict[str, Any]:
        item_id = self._episode_id(episode)
        parent = {"source": self.id, "snapshot_id": snap, "item_type": "series", "item_id": self._series_id(series)}
        difficulty = episode.get("program_level") or episode.get("modality")
        tags = list(dict.fromkeys([
            difficulty or "", episode.get("reference_kind", ""), *episode.get("title_target_areas", []),
            *episode.get("title_training_focus", []),
        ]))
        source_fields = {key: episode.get(key) for key in (
            "program_level", "level_position", "reference_kind", "modality", "known_required_equipment",
            "title_target_areas", "title_training_focus", "title_matches", "review_status", "modality_mix",
            "exercise_list", "blocks", "equipment", "actual_intensity", "risk_tags",
        ) if key in episode}
        source_fields.update({
            "duration_seconds": episode["duration_seconds"], "source_url": episode["source_url"],
            "equipment_scope": series.get("equipment_scope", []),
        })
        return {
            "ref": {"source": self.id, "snapshot_id": snap, "item_type": episode["item_type"], "item_id": item_id},
            "title": episode["title"], "item_type": episode["item_type"], "summary": "",
            "duration_minutes": math.ceil(episode["duration_seconds"] / 60), "difficulty": difficulty,
            "tags": [tag for tag in tags if tag], "parent_ref": parent, "position": episode["index"],
            "source_fields": source_fields,
        }

    def _all(self) -> tuple[dict[str, Any], list[dict[str, Any]], str]:
        _, series, episodes, snap = self._data()
        return series, [self._series_envelope(series, snap), *(self._episode_envelope(series, episode, snap) for episode in episodes)], snap

    def search(self, request: dict[str, Any], filters: Any, limit: int) -> tuple[int, list[dict[str, Any]]]:
        filters = validate_filters(filters, {
            "item_type", "program_level", "title_target_area", "title_training_focus",
            "min_duration_minutes", "max_duration_minutes",
        })
        wanted_types = set(request.get("item_types") or []) | filter_values(filters, "item_type")
        levels = filter_values(filters, "program_level")
        areas = filter_values(filters, "title_target_area")
        focuses = filter_values(filters, "title_training_focus")
        minimum, maximum = duration_bounds(filters, request)
        wanted = terms(request.get("query"))
        _, items, _ = self._all()
        ranked = []
        for item in items:
            fields = item["source_fields"]
            duration = item.get("duration_minutes")
            if wanted_types and item["item_type"] not in wanted_types:
                continue
            if levels and fields.get("program_level") not in levels:
                continue
            if areas and not areas.issubset(set(fields.get("title_target_areas", []))):
                continue
            if focuses and not focuses.issubset(set(fields.get("title_training_focus", []))):
                continue
            if minimum is not None and (duration is None or duration < minimum) or maximum is not None and (duration is None or duration > maximum):
                continue
            weighted = [(10, item["title"]), (6, item["tags"]), (3, fields.get("reference_kind"))]
            searchable = [(weight, text(value).casefold()) for weight, value in weighted]
            if wanted and not all(any(term in value for _, value in searchable) for term in wanted):
                continue
            score = sum(weight for term in wanted for weight, value in searchable if term in value)
            ranked.append((-score, item.get("position") or 0, item["ref"]["item_id"], item))
        ranked.sort(key=lambda value: value[:3])
        return len(ranked), [value[3] for value in ranked[:limit]]

    def get(self, ref: dict[str, Any]) -> dict[str, Any]:
        series, items, snap = self._all()
        if ref.get("snapshot_id") != snap:
            raise CatalogError("unknown_ref", "Bilibili Cheese reference does not match the current snapshot")
        item = next((item for item in items if item["ref"]["item_id"] == ref.get("item_id") and item["item_type"] == ref.get("item_type")), None)
        if item is None:
            raise CatalogError("unknown_ref", f"unknown Bilibili Cheese item: {ref.get('item_id')}")
        if item["item_type"] == "series":
            native = {key: value for key, value in series.items() if key != "episodes"}
            native["episode_count"] = len(series["episodes"])
        else:
            _, _, episodes, _ = self._data()
            native = next(episode for episode in episodes if self._episode_id(episode) == ref["item_id"])
        return {**item, "native": native}

    def children(self, parent: dict[str, Any], cursor: Any, limit: int) -> dict[str, Any]:
        series, items, snap = self._all()
        expected = self._series_id(series)
        if parent.get("snapshot_id") != snap or parent.get("item_type") != "series" or parent.get("item_id") != expected:
            raise CatalogError("unknown_ref", "unknown Bilibili Cheese parent reference")
        try:
            start = int(cursor or 0)
        except (TypeError, ValueError) as exc:
            raise CatalogError("invalid_input", "cursor must be a non-negative integer") from exc
        if start < 0 or str(start) != str(cursor or 0):
            raise CatalogError("invalid_input", "cursor must be a non-negative integer")
        children = items[1:]
        page = children[start:start + limit]
        return {"items": page, "next_cursor": str(start + limit) if start + limit < len(children) else None}
