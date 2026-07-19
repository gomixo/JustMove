#!/usr/bin/env python3
"""Query multiple immutable workout catalogs through one compact JSON interface."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from catalog_sources import BilibiliCheeseSource, LocalSource, OppoHealthSource
from catalog_sources.common import CatalogError


def build_sources(skill_dir: Path) -> dict[str, Any]:
    references = skill_dir / "references"
    return {
        "oppo_health": OppoHealthSource(references / "oppo-health-courses.json"),
        "bilibili_cheese": BilibiliCheeseSource(references / "bilibili-cheese-courses.json"),
        "local": LocalSource(references / "sample-courses.json"),
    }


def input_object() -> dict[str, Any]:
    try:
        value = json.load(sys.stdin)
    except json.JSONDecodeError as exc:
        raise CatalogError("invalid_input", f"invalid JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise CatalogError("invalid_input", "input must be an object")
    return value


def choose_sources(request: dict[str, Any], sources: dict[str, Any]) -> list[str]:
    selected = request.get("sources", list(sources))
    if not isinstance(selected, list) or not all(isinstance(item, str) for item in selected):
        raise CatalogError("invalid_input", "sources must be an array of strings")
    unknown = set(selected) - set(sources)
    if unknown:
        raise CatalogError("unknown_source", f"unknown sources: {', '.join(sorted(unknown))}")
    return selected


def validate_ref(ref: Any, sources: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(ref, dict) or not all(isinstance(ref.get(key), str) and ref[key] for key in ("source", "snapshot_id", "item_type", "item_id")):
        raise CatalogError("invalid_input", "each ref requires source, snapshot_id, item_type and item_id")
    if ref["source"] not in sources:
        raise CatalogError("unknown_source", f"unknown source: {ref['source']}")
    return ref


def children_page(source: Any, parent_ref: dict[str, Any], cursor: Any, limit: int) -> dict[str, Any]:
    if not source.hierarchical or not hasattr(source, "children"):
        raise CatalogError("unsupported_operation", f"source {source.id} does not support children")
    return source.children(parent_ref, cursor, limit)


def run(command: str, request: dict[str, Any], sources: dict[str, Any]) -> dict[str, Any]:
    if command == "sources":
        return {"sources": [source.describe() for source in sources.values()]}
    if command == "overview":
        return {"sources": {source_id: sources[source_id].overview() for source_id in choose_sources(request, sources)}}
    if command == "search":
        selected = choose_sources(request, sources)
        item_types = request.get("item_types")
        if item_types is not None and (not isinstance(item_types, list) or not all(isinstance(item, str) for item in item_types)):
            raise CatalogError("invalid_input", "item_types must be an array of strings")
        limit = request.get("limit_per_source", 6)
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 20:
            raise CatalogError("invalid_input", "limit_per_source must be from 1 to 20")
        source_filters = request.get("source_filters", {})
        if not isinstance(source_filters, dict) or set(source_filters) - set(selected):
            raise CatalogError("invalid_input", "source_filters must only contain selected sources")
        result = {}
        for source_id in selected:
            source = sources[source_id]
            if item_types is not None and not set(item_types).intersection(source.item_types):
                result[source_id] = {"total_matches": 0, "results": []}
                continue
            total, items = source.search(request, source_filters.get(source_id), limit)
            result[source_id] = {"total_matches": total, "results": items}
        return {"results_by_source": result}
    if command == "get":
        refs = request.get("refs")
        if not isinstance(refs, list) or not 1 <= len(refs) <= 5:
            raise CatalogError("invalid_input", "refs must contain from 1 to 5 references")
        return {"items": [sources[(ref := validate_ref(value, sources))["source"]].get(ref) for value in refs]}
    if command == "children":
        ref = validate_ref(request.get("parent_ref"), sources)
        limit = request.get("limit", 10)
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 20:
            raise CatalogError("invalid_input", "limit must be from 1 to 20")
        return children_page(sources[ref["source"]], ref, request.get("cursor"), limit)
    raise CatalogError("invalid_input", f"unknown command: {command}")


def self_test(skill_dir: Path) -> None:
    sources = build_sources(skill_dir)
    raw = skill_dir / "references" / "oppo-health-courses.json"
    bilibili_raw = skill_dir / "references" / "bilibili-cheese-courses.json"
    before = raw.read_bytes(), bilibili_raw.read_bytes()
    assert [item["id"] for item in run("sources", {}, sources)["sources"]] == ["oppo_health", "bilibili_cheese", "local"]
    overview = run("overview", {}, sources)["sources"]
    assert overview["oppo_health"]["total"] == 518 and overview["local"]["total"] == 13
    assert overview["bilibili_cheese"]["total"] == 98
    assert overview["bilibili_cheese"]["item_types"] == {"reference": 6, "series": 1, "session": 91}
    assert overview["bilibili_cheese"]["program_levels"] == {"advanced": 30, "beginner": 30, "intermediate": 30}
    assert overview["oppo_health"]["categories"] == {
        "体态": 21, "保持健康": 64, "减脂": 139, "周期塑形课程": 14, "塑形": 267, "拉伸": 13,
    }
    found = run("search", {"sources": ["oppo_health"], "query": ["肩颈"], "max_duration_minutes": 20}, sources)
    hits = found["results_by_source"]["oppo_health"]["results"]
    assert hits and len(hits) <= 6 and all(hit["duration_minutes"] <= 20 for hit in hits)
    item = run("get", {"refs": [hits[0]["ref"]]}, sources)["items"][0]
    assert item["native"]["id"] == hits[0]["ref"]["item_id"]
    bilibili = run("search", {
        "sources": ["bilibili_cheese"], "query": ["下腹"], "item_types": ["session"],
        "source_filters": {"bilibili_cheese": {"program_level": ["advanced"], "title_target_area": ["lower_abs"]}},
    }, sources)["results_by_source"]["bilibili_cheese"]
    assert bilibili["total_matches"] and all(hit["item_type"] == "session" for hit in bilibili["results"])
    assert all(hit["source_fields"]["program_level"] == "advanced" for hit in bilibili["results"])
    assert all(hit["duration_minutes"] * 60 >= hit["source_fields"]["duration_seconds"] for hit in bilibili["results"])
    back = run("search", {"sources": ["bilibili_cheese"], "query": ["背部强化"], "item_types": ["session"]}, sources)["results_by_source"]["bilibili_cheese"]["results"][0]
    assert back["source_fields"]["title_target_areas"] == ["back"]
    assert back["source_fields"]["title_training_focus"] == ["fat_loss", "strength_focus"]
    series = run("search", {"sources": ["bilibili_cheese"], "item_types": ["series"]}, sources)["results_by_source"]["bilibili_cheese"]["results"][0]
    first_page = run("children", {"parent_ref": series["ref"], "limit": 20}, sources)
    second_page = run("children", {"parent_ref": series["ref"], "cursor": first_page["next_cursor"], "limit": 20}, sources)
    assert [item["position"] for item in first_page["items"]] == list(range(1, 21))
    assert [item["position"] for item in second_page["items"]] == list(range(21, 41))
    recovery = next(item for item in second_page["items"] if item["position"] == 37)
    assert recovery["item_type"] == "session" and recovery["source_fields"]["modality"] == "recovery"
    assert recovery["source_fields"]["known_required_equipment"] == ["foam_roller"]
    try:
        run("search", {"sources": ["oppo_health"], "source_filters": {"oppo_health": {"unknown": 1}}}, sources)
    except CatalogError as exc:
        assert exc.code == "unsupported_filter"
    else:
        raise AssertionError("unknown filters must fail")
    try:
        run("search", {"sources": ["oppo_health"], "source_filters": {"oppo_health": {"category": "保持健康"}}}, sources)
    except CatalogError as exc:
        assert exc.code == "invalid_input"
    else:
        raise AssertionError("filter arrays must be validated")
    try:
        run("get", {"refs": [hits[0]["ref"]] * 6}, sources)
    except CatalogError as exc:
        assert exc.code == "invalid_input"
    else:
        raise AssertionError("get limit must be enforced")

    class SeriesSource:
        id = "series_test"; hierarchical = True
        def children(self, parent: dict[str, Any], cursor: Any, limit: int) -> dict[str, Any]:
            start = int(cursor or 0); lessons = list(range(60))[start:start + limit]
            return {"items": lessons, "next_cursor": str(start + limit) if start + limit < 60 else None}

    first = children_page(SeriesSource(), {}, None, 10)
    second = children_page(SeriesSource(), {}, first["next_cursor"], 10)
    assert first["items"] == list(range(10)) and second["items"] == list(range(10, 20))
    assert (raw.read_bytes(), bilibili_raw.read_bytes()) == before
    print("course catalog checks passed")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", nargs="?", choices=("sources", "overview", "search", "get", "children"), default="sources")
    parser.add_argument("--skill-dir", type=Path, default=Path(__file__).resolve().parent.parent)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    try:
        if args.self_test:
            self_test(args.skill_dir)
            return 0
        request = {} if args.command == "sources" else input_object()
        json.dump(run(args.command, request, build_sources(args.skill_dir)), sys.stdout, ensure_ascii=False, indent=2)
        sys.stdout.write("\n")
        return 0
    except (CatalogError, OSError) as exc:
        json.dump({"error": {"code": getattr(exc, "code", "catalog_error"), "message": str(exc)}}, sys.stdout, ensure_ascii=False, indent=2)
        sys.stdout.write("\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
