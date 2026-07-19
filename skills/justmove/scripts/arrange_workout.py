#!/usr/bin/env python3
"""Deterministic, stateless JustMove V0 workout arranger."""

from __future__ import annotations

import argparse
import copy
import json
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any


CATALOG_PATH = Path(__file__).resolve().parent.parent / "references" / "sample-courses.json"
FEEDBACK_FIELDS = [
    "completed",
    "actual_duration_minutes",
    "session_rpe",
    "difficult_movements",
    "pain_during_or_after",
]
LIMITATION_RISKS = {
    "knee_sensitive": {"deep_knee_flexion", "impact", "knee_dominant"},
    "shoulder_sensitive": {"overhead", "shoulder_load"},
    "low_back_sensitive": {"loaded_hip_hinge"},
    "wrist_sensitive": {"wrist_extension", "wrist_load"},
    "ankle_sensitive": {"impact", "balance"},
    "balance_limited": {"balance"},
}
PAIN_AREA_LIMITATION = {
    "knee": "knee_sensitive",
    "shoulder": "shoulder_sensitive",
    "low_back": "low_back_sensitive",
    "wrist": "wrist_sensitive",
    "ankle": "ankle_sensitive",
}


class InputError(ValueError):
    def __init__(self, field: str, message: str):
        super().__init__(message)
        self.field = field


def require_enum(value: Any, field: str, allowed: set[str]) -> str:
    if value not in allowed:
        raise InputError(field, f"must be one of: {', '.join(sorted(allowed))}")
    return value


def require_list(value: Any, field: str) -> list[Any]:
    if not isinstance(value, list):
        raise InputError(field, "must be an array")
    return value


def require_string_list(value: Any, field: str) -> list[str]:
    items = require_list(value, field)
    if not all(isinstance(item, str) for item in items):
        raise InputError(field, "must contain only strings")
    return items


def parse_day(value: Any, field: str) -> date:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise InputError(field, "must use YYYY-MM-DD") from exc


def validate(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise InputError("$", "input must be a JSON object")
    for key in ("as_of_date", "profile", "today", "recent_sessions"):
        if key not in payload:
            raise InputError(key, "is required")

    as_of = parse_day(payload["as_of_date"], "as_of_date")
    profile = payload["profile"]
    today = payload["today"]
    sessions = payload["recent_sessions"]
    if not isinstance(profile, dict):
        raise InputError("profile", "must be an object")
    if not isinstance(today, dict):
        raise InputError("today", "must be an object")
    require_list(sessions, "recent_sessions")

    age = profile.get("age")
    if not isinstance(age, int) or isinstance(age, bool) or not 18 <= age <= 64:
        raise InputError("profile.age", "V0 requires an integer from 18 to 64")
    require_enum(profile.get("population"), "profile.population", {"healthy_adult"})
    require_enum(profile.get("goal"), "profile.goal", {"general_fitness", "basic_strength", "general_conditioning"})
    require_enum(profile.get("experience"), "profile.experience", {"inactive", "beginner", "regular"})
    require_enum(profile.get("screening"), "profile.screening", {"cleared", "unknown", "follow_up_required"})
    limitations = require_string_list(profile.get("limitations", []), "profile.limitations")
    for index, limitation in enumerate(limitations):
        require_enum(limitation, f"profile.limitations[{index}]", set(LIMITATION_RISKS))
    if not isinstance(profile.get("limitations_notes", ""), str):
        raise InputError("profile.limitations_notes", "must be a string")

    minutes = today.get("available_minutes")
    if not isinstance(minutes, int) or isinstance(minutes, bool) or minutes < 0:
        raise InputError("today.available_minutes", "must be a non-negative integer")
    require_enum(today.get("location"), "today.location", {"home", "gym", "office", "outdoors", "travel"})
    require_string_list(today.get("equipment", []), "today.equipment")
    require_enum(today.get("readiness"), "today.readiness", {"very_low", "low", "normal", "good"})
    soreness = today.get("soreness", {})
    pain = today.get("pain", {})
    if not isinstance(soreness, dict) or not isinstance(pain, dict):
        raise InputError("today", "soreness and pain must be objects")
    for field, value in (("today.soreness.level", soreness.get("level")), ("today.soreness.areas", soreness.get("areas")), ("today.pain.status", pain.get("status")), ("today.pain.areas", pain.get("areas")), ("today.warning_symptoms", today.get("warning_symptoms"))):
        if value is None:
            raise InputError(field, "is required; status is never inferred")
    require_enum(soreness["level"], "today.soreness.level", {"none", "mild", "moderate", "high"})
    require_string_list(soreness["areas"], "today.soreness.areas")
    require_enum(pain["status"], "today.pain.status", {"none", "stable_mild", "new", "sharp", "worsening", "function_limiting"})
    pain_areas = require_string_list(pain["areas"], "today.pain.areas")
    for index, area in enumerate(pain_areas):
        require_enum(area, f"today.pain.areas[{index}]", set(PAIN_AREA_LIMITATION))
    require_string_list(today["warning_symptoms"], "today.warning_symptoms")

    seen_plan_ids: set[str] = set()
    for index, session in enumerate(sessions):
        field = f"recent_sessions[{index}]"
        if not isinstance(session, dict):
            raise InputError(field, "must be an object")
        plan_id = session.get("plan_id")
        if not isinstance(plan_id, str) or not plan_id:
            raise InputError(f"{field}.plan_id", "must be a non-empty string")
        if plan_id in seen_plan_ids:
            raise InputError(f"{field}.plan_id", "must be unique")
        seen_plan_ids.add(plan_id)
        if session.get("feedback_confirmed") is not True:
            raise InputError(f"{field}.feedback_confirmed", "must be true; pending or inferred sessions are not training history")
        parse_day(session.get("date"), f"{field}.date")
        require_enum(session.get("modality"), f"{field}.modality", {"aerobic", "strength", "mobility", "recovery"})
        duration = session.get("duration_minutes", 0)
        ratio = session.get("completed_ratio", 0)
        rpe = session.get("session_rpe", 0)
        target = session.get("target_rpe", [0, 10])
        if not isinstance(duration, (int, float)) or duration < 0:
            raise InputError(f"{field}.duration_minutes", "must be non-negative")
        if not isinstance(ratio, (int, float)) or not 0 <= ratio <= 1:
            raise InputError(f"{field}.completed_ratio", "must be from 0 to 1")
        if not isinstance(rpe, (int, float)) or not 0 <= rpe <= 10:
            raise InputError(f"{field}.session_rpe", "must be from 0 to 10")
        if not isinstance(target, list) or len(target) != 2 or not all(isinstance(x, (int, float)) for x in target):
            raise InputError(f"{field}.target_rpe", "must be [minimum, maximum]")
        require_enum(session.get("pain_response", "none"), f"{field}.pain_response", {"none", "unchanged", "improved", "worsened", "new"})
    result = copy.deepcopy(payload)
    result["_as_of"] = as_of
    return result


def load_catalog() -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    courses = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    return courses, {course["id"]: course for course in courses}


def rolling_week(payload: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    as_of = payload["_as_of"]
    start = as_of - timedelta(days=6)
    sessions = [s for s in payload["recent_sessions"] if start <= parse_day(s["date"], "recent_sessions.date") <= as_of]
    aerobic_minutes = 0.0
    strength_dates: set[str] = set()
    for session in sessions:
        ratio = float(session.get("completed_ratio", 0))
        activities = session.get("activities") or [session]
        actual = sum(float(item.get("actual_duration_minutes", item.get("duration_minutes", 0))) for item in activities if isinstance(item, dict))
        if session["modality"] == "aerobic":
            intensity = session.get("intensity", "moderate")
            aerobic_minutes += actual * (2 if intensity == "vigorous" else 1 if intensity == "moderate" else 0)
        if session["modality"] == "strength" and ratio >= 0.5:
            strength_dates.add(session["date"])

    experience = payload["profile"]["experience"]
    if experience == "inactive":
        aerobic_target = min(150, int(aerobic_minutes) + 15)
        strength_target = min(2, len(strength_dates) + 1)
        target_basis = "baseline_plus_one_feasible_session"
    else:
        aerobic_target = 150
        strength_target = 2
        target_basis = "guideline_direction"

    aerobic_gap = max(0, aerobic_target - int(aerobic_minutes))
    strength_gap = max(0, strength_target - len(strength_dates))
    if strength_gap:
        gap = "strength"
    elif aerobic_gap:
        gap = "aerobic"
    else:
        gap = "none"
    context = {
        "window": {"from": start.isoformat(), "through": as_of.isoformat()},
        "moderate_equivalent_aerobic_minutes": int(round(aerobic_minutes)),
        "strength_days": len(strength_dates),
        "targets": {"aerobic_minutes": aerobic_target, "strength_days": strength_target, "basis": target_basis},
        "gaps": {"aerobic_minutes": aerobic_gap, "strength_days": strength_gap},
        "primary_gap": gap,
        "long_term_direction": {"aerobic_minutes_range": [150, 300], "strength_days_minimum": 2},
    }
    return context, sorted(sessions, key=lambda s: (s["date"], s.get("course_id", "")))


def feedback_state(sessions: list[dict[str, Any]]) -> tuple[str, list[dict[str, str]]]:
    if not sessions:
        return "hold", []
    latest = sessions[-1]
    bad = (
        float(latest.get("completed_ratio", 0)) < 0.75
        or latest.get("pain_response") in {"worsened", "new"}
        or float(latest.get("session_rpe", 0)) > float(latest.get("target_rpe", [0, 10])[1])
    )
    if bad:
        return "down", [{"id": "FEEDBACK_DOWNSTEP", "effect": "completion, RPE or pain feedback lowers one dose step", "calibration": "product_heuristic"}]

    if len(sessions) >= 2:
        last_two = sessions[-2:]
        good = all(
            float(s.get("completed_ratio", 0)) >= 0.9
            and float(s.get("session_rpe", 0)) <= float(s.get("target_rpe", [0, 10])[1])
            and s.get("pain_response", "none") in {"none", "unchanged", "improved"}
            for s in last_two
        )
        same_modality = last_two[0]["modality"] == last_two[1]["modality"]
        if good and same_modality:
            return "up", [{"id": "TWO_SUCCESS_UPSTEP", "effect": "only time may increase by one catalog step", "calibration": "product_heuristic"}]
    return "hold", []


def defer_result(context: dict[str, Any], reasons: list[str], evidence: list[str]) -> dict[str, Any]:
    return {
        "decision": "defer",
        "weekly_context": context,
        "session": None,
        "shorter_option": None,
        "reasons": reasons,
        "evidence": evidence,
        "heuristics_applied": [],
        "feedback_request": {"required": False, "fields": []},
    }


def choose_modality(payload: dict[str, Any], context: dict[str, Any], sessions: list[dict[str, Any]]) -> tuple[str, list[str], list[dict[str, str]]]:
    today = payload["today"]
    reasons: list[str] = []
    heuristics: list[dict[str, str]] = []
    if today["readiness"] in {"very_low", "low"} or today["soreness"]["level"] == "high":
        reasons.append("今天的精力或肌肉酸痛更适合恢复性活动。")
        return "recovery", reasons, heuristics
    if context["primary_gap"] == "none":
        reasons.append("滚动七天目标已满足，无需补偿性堆量。")
        return "recovery", reasons, heuristics

    modality = context["primary_gap"]
    yesterday = payload["_as_of"] - timedelta(days=1)
    if modality == "strength" and any(s["modality"] == "strength" and parse_day(s["date"], "date") == yesterday and not s.get("muscle_groups") for s in sessions):
        modality = "aerobic" if context["gaps"]["aerobic_minutes"] else "recovery"
        heuristics.append({"id": "AVOID_UNKNOWN_CONSECUTIVE_STRENGTH", "effect": "keeps the legacy conservative rule when muscle groups are unavailable", "calibration": "conservative_strategy"})
    reasons.append("优先处理滚动七天中最重要且今天可执行的训练缺口。")
    return modality, reasons, heuristics


def compatible(course: dict[str, Any], payload: dict[str, Any], modality: str, light_only: bool) -> bool:
    today = payload["today"]
    profile = payload["profile"]
    wanted = {"recovery", "mobility"} if modality == "recovery" else {modality}
    available = set(today.get("equipment", []))
    if course.get("shorter_only") or course["modality"] not in wanted:
        return False
    if course["duration_minutes"] > today["available_minutes"] or today["location"] not in course["locations"]:
        return False
    if not set(course["equipment"]).issubset(available):
        return False
    if profile["experience"] not in course["experience"]:
        return False
    if light_only and course["intensity"] not in {"recovery", "light"}:
        return False
    excluded = set(today["soreness"]["areas"]) if today["soreness"]["level"] in {"mild", "moderate"} else set()
    if excluded and (excluded & set(course.get("muscle_groups", [])) or "full_body" in course.get("muscle_groups", [])):
        return False
    limitations = set(profile.get("limitations", []))
    limitations.update(PAIN_AREA_LIMITATION[area] for area in today.get("pain", {}).get("areas", []))
    blocked_risks = set().union(*(LIMITATION_RISKS[item] for item in limitations)) if limitations else set()
    if blocked_risks & set(course.get("risk_tags", [])):
        return False
    yesterday = payload["_as_of"] - timedelta(days=1)
    for session in payload["recent_sessions"]:
        if session.get("modality") == "strength" and parse_day(session.get("date"), "date") == yesterday and session.get("muscle_groups"):
            if set(session["muscle_groups"]) & set(course.get("muscle_groups", [])):
                return False
    return True


def select_course(courses: list[dict[str, Any]], payload: dict[str, Any], modality: str, adjustment: str, sessions: list[dict[str, Any]], light_only: bool) -> dict[str, Any] | None:
    candidates = sorted(
        (c for c in courses if compatible(c, payload, modality, light_only)),
        key=lambda c: (c["duration_minutes"], len(c["equipment"]), c["id"]),
    )
    if not candidates:
        return None

    same = [s for s in sessions if s["modality"] == modality]
    if adjustment == "down" and len(candidates) > 1:
        normal_index = len(candidates) - 1
        return candidates[max(0, normal_index - 1)]
    if adjustment == "up" and same:
        baseline = float(same[-1].get("duration_minutes", 0))
        longer = [c for c in candidates if c["duration_minutes"] > baseline]
        if longer:
            return longer[0]
    return candidates[-1]


def course_view(course: dict[str, Any]) -> dict[str, Any]:
    return {
        "course_id": course["id"],
        "title": course["title"],
        "duration_minutes": course["duration_minutes"],
        "intensity": course["intensity"],
        "target_session_rpe": course["target_rpe"],
        "talk_test": course["talk_test"],
        "equipment": course["equipment"],
        "muscle_groups": course["muscle_groups"],
        "sets_per_movement": course["sets_per_movement"],
        "blocks": course["blocks"],
    }


def prepare(raw: dict[str, Any]) -> dict[str, Any]:
    """Return a safe dose prescription without selecting a catalog item."""
    payload = validate(raw)
    context, sessions = rolling_week(payload)
    profile = payload["profile"]
    today = payload["today"]
    if profile["screening"] == "follow_up_required":
        return defer_result(context, ["活动准备筛查提示需要进一步评估；完成筛查或咨询合格专业人士后再编排训练。"], ["PARQ_PLUS_2025"])
    if today["warning_symptoms"]:
        return defer_result(context, ["存在警示症状，V0 不生成训练课程；请寻求适当的专业意见。"], ["PARQ_PLUS_2025"])
    if today["pain"]["status"] in {"new", "sharp", "worsening", "function_limiting"}:
        return defer_result(context, ["疼痛为新发、尖锐、加重或影响功能，V0 不作诊断也不生成训练课程。"], ["PARQ_PLUS_2025"])
    if today["available_minutes"] < 5:
        return {
            "decision": "rest", "weekly_context": context, "prescription": None,
            "reasons": ["今天不足 5 分钟，先休息并在下次重新计算滚动七天缺口。"],
            "evidence": ["WHO_2020_ADULT_ACTIVITY"], "heuristics_applied": [],
            "feedback_request": {"required": False, "fields": []},
        }

    unknown_screening = profile["screening"] == "unknown"
    if unknown_screening:
        modality = "recovery"
        reasons = ["筛查状态未知，只安排轻量活动；请先完成 PAR-Q+。"]
        modality_heuristics: list[dict[str, str]] = []
    else:
        modality, reasons, modality_heuristics = choose_modality(payload, context, sessions)
    adjustment, feedback_heuristics = feedback_state(sessions)
    if today["soreness"]["level"] == "moderate":
        adjustment = "down"
    if modality == "recovery":
        adjustment = "hold"
    light_only = unknown_screening or today["readiness"] in {"very_low", "low"}
    heuristics = modality_heuristics + (feedback_heuristics if adjustment != "hold" else [])
    if profile["experience"] == "inactive":
        heuristics.append({"id": "INACTIVE_BASELINE_PLUS_ONE", "effect": "targets one feasible session above the current seven-day baseline", "calibration": "product_heuristic"})
    return {
        "decision": "recovery" if modality == "recovery" else "train",
        "weekly_context": context,
        "prescription": {
            "modality": modality,
            "max_duration_minutes": today["available_minutes"],
            "light_only": light_only,
            "adjustment": adjustment,
            "location": today["location"],
            "equipment": today["equipment"],
            "experience": profile["experience"],
            "limitations": profile.get("limitations", []),
            "pain_areas": today["pain"].get("areas", []),
            "excluded_muscle_groups": today["soreness"]["areas"] if today["soreness"]["level"] in {"mild", "moderate"} else [],
            "target_rpe_max": 5 if today["soreness"]["level"] == "moderate" else 7,
        },
        "reasons": reasons,
        "evidence": ["WHO_2020_ADULT_ACTIVITY", "ACSM_FITTVP"] + (["PARQ_PLUS_2025"] if unknown_screening else []),
        "heuristics_applied": heuristics,
        "feedback_request": {"required": False, "fields": []},
    }


def arrange(raw: dict[str, Any]) -> dict[str, Any]:
    payload = validate(raw)
    courses, by_id = load_catalog()
    context, sessions = rolling_week(payload)
    profile = payload["profile"]
    today = payload["today"]

    if profile["screening"] == "follow_up_required":
        return defer_result(context, ["活动准备筛查提示需要进一步评估；完成筛查或咨询合格专业人士后再编排训练。"], ["PARQ_PLUS_2025"])
    if today["warning_symptoms"]:
        return defer_result(context, ["存在警示症状，V0 不生成训练课程；请寻求适当的专业意见。"], ["PARQ_PLUS_2025"])
    if today["pain"]["status"] in {"new", "sharp", "worsening", "function_limiting"}:
        return defer_result(context, ["疼痛为新发、尖锐、加重或影响功能，V0 不作诊断也不生成训练课程。"], ["PARQ_PLUS_2025"])
    if today["available_minutes"] < 5:
        return {
            "decision": "rest", "weekly_context": context, "session": None, "shorter_option": None,
            "reasons": ["今天不足 5 分钟，先休息并在下次重新计算滚动七天缺口。"],
            "evidence": ["WHO_2020_ADULT_ACTIVITY"], "heuristics_applied": [],
            "feedback_request": {"required": False, "fields": []},
        }

    unknown_screening = profile["screening"] == "unknown"
    if unknown_screening:
        modality = "recovery"
        reasons = ["筛查状态未知，只安排轻量活动；请先完成 PAR-Q+。"]
        modality_heuristics: list[dict[str, str]] = []
    else:
        modality, reasons, modality_heuristics = choose_modality(payload, context, sessions)

    adjustment, feedback_heuristics = feedback_state(sessions)
    if today["soreness"]["level"] == "moderate":
        adjustment = "down"
    if modality == "recovery":
        adjustment = "hold"
    light_only = unknown_screening or today["readiness"] in {"very_low", "low"}
    course = select_course(courses, payload, modality, adjustment, sessions, light_only)
    if course is None:
        return {
            "decision": "rest", "weekly_context": context, "session": None, "shorter_option": None,
            "reasons": reasons + ["静态课程库中没有同时满足时间、地点、器械和身体限制的课程。"],
            "evidence": ["WHO_2020_ADULT_ACTIVITY"], "heuristics_applied": modality_heuristics + feedback_heuristics,
            "feedback_request": {"required": False, "fields": []},
        }

    shorter = by_id[course["shorter_course_id"]]
    if shorter["duration_minutes"] >= course["duration_minutes"] or not set(shorter["equipment"]).issubset(set(course["equipment"])):
        raise RuntimeError(f"invalid shorter option for {course['id']}")
    decision = "recovery" if course["modality"] in {"recovery", "mobility"} else "train"
    progression = "hold"
    if adjustment == "down":
        progression = "reduce_time_one_catalog_step"
        reasons.append("最近一次完成度、RPE 或疼痛反馈提示本次下降一个剂量档。")
    elif adjustment == "up":
        progression = "increase_time_one_catalog_step"
        reasons.append("最近两次合理完成且无疼痛，本次只提升时间一个维度。")

    evidence = list(dict.fromkeys(course["evidence_tags"] + (["PARQ_PLUS_2025"] if unknown_screening else [])))
    session = course_view(course)
    session["fitt_vp"] = {
        "frequency": "由滚动七天账本决定",
        "intensity": {"level": course["intensity"], "session_rpe": course["target_rpe"], "talk_test": course["talk_test"]},
        "time_minutes": course["duration_minutes"],
        "type": course["modality"],
        "volume": "本次时长；力量训练按列出的组数完成且不练到力竭",
        "progression": progression,
    }
    heuristics = modality_heuristics + (feedback_heuristics if adjustment != "hold" else [])
    if profile["experience"] == "inactive":
        heuristics.append({"id": "INACTIVE_BASELINE_PLUS_ONE", "effect": "targets one feasible session above the current seven-day baseline", "calibration": "product_heuristic"})
    return {
        "decision": decision,
        "weekly_context": context,
        "session": session,
        "shorter_option": course_view(shorter),
        "reasons": reasons,
        "evidence": evidence,
        "heuristics_applied": heuristics,
        "feedback_request": {"required": True, "fields": FEEDBACK_FIELDS},
    }


def sample_payload() -> dict[str, Any]:
    return {
        "as_of_date": "2026-07-16",
        "profile": {"age": 34, "population": "healthy_adult", "goal": "general_fitness", "experience": "beginner", "screening": "cleared", "limitations": []},
        "today": {"available_minutes": 20, "location": "home", "equipment": [], "readiness": "normal", "soreness": {"level": "none", "areas": []}, "pain": {"status": "none", "areas": []}, "warning_symptoms": []},
        "recent_sessions": [],
    }


def session(day: str, modality: str, minutes: int, ratio: float = 1, rpe: float = 4, target: list[int] | None = None, pain: str = "none") -> dict[str, Any]:
    return {"plan_id": f"{day}-{modality}", "date": day, "course_id": f"test-{day}-{modality}", "modality": modality, "duration_minutes": minutes, "intensity": "moderate", "completed_ratio": ratio, "session_rpe": rpe, "target_rpe": target or [3, 5], "muscle_groups": [], "pain_response": pain, "feedback_confirmed": True}


def self_test() -> None:
    checked: list[dict[str, Any]] = []

    courses, by_id = load_catalog()
    for course in courses:
        assert sum(block["minutes"] for block in course["blocks"]) == course["duration_minutes"]
        assert isinstance(course.get("risk_tags"), list)
        if not course["shorter_only"]:
            shorter = by_id[course["shorter_course_id"]]
            assert shorter["duration_minutes"] < course["duration_minutes"]
            assert set(shorter["equipment"]).issubset(set(course["equipment"]))
            assert set(shorter["risk_tags"]).issubset(set(course["risk_tags"]))
            if course["modality"] == "strength" and course["sets_per_movement"] == 2:
                assert shorter["sets_per_movement"] <= 1

    p = sample_payload()
    result = arrange(p); checked.append(result)
    assert result["decision"] == "train" and result["session"]["fitt_vp"]["type"] == "strength"

    p = sample_payload(); p["recent_sessions"] = [session("2026-07-13", "strength", 20), session("2026-07-15", "strength", 20)]
    result = arrange(p); checked.append(result)
    assert result["session"]["fitt_vp"]["type"] == "aerobic"

    p = sample_payload(); p["today"]["available_minutes"] = 10
    result = arrange(p); checked.append(result)
    assert result["session"]["duration_minutes"] <= 10 and result["shorter_option"]["duration_minutes"] < result["session"]["duration_minutes"]

    p = sample_payload(); p["today"].update({"available_minutes": 10, "location": "travel", "equipment": []})
    result = arrange(p); checked.append(result)
    assert result["session"]["equipment"] == []

    p = sample_payload(); p["today"]["soreness"] = {"level": "moderate", "areas": ["legs"]}
    result = prepare(p)
    assert result["decision"] == "train" and result["prescription"]["adjustment"] == "down" and result["prescription"]["excluded_muscle_groups"] == ["legs"]

    p = sample_payload(); p["today"]["soreness"] = {"areas": ["legs"]}
    try:
        prepare(p)
    except InputError as exc:
        assert exc.field == "today.soreness.level"
    else:
        raise AssertionError("missing status must not be inferred")

    p = sample_payload(); p["today"]["pain"] = {"status": "sharp", "areas": ["knee"]}
    result = arrange(p); checked.append(result)
    assert result["decision"] == "defer" and result["session"] is None

    p = sample_payload(); p["recent_sessions"] = [session("2026-07-13", "strength", 20), session("2026-07-14", "strength", 20), session("2026-07-15", "aerobic", 20, ratio=.5, rpe=7)]
    result = arrange(p); checked.append(result)
    assert result["session"]["course_id"] == "aerobic-walk-15" and result["session"]["fitt_vp"]["progression"].startswith("reduce")

    p = sample_payload(); p["recent_sessions"] = [session("2026-07-12", "strength", 20), session("2026-07-13", "strength", 20), session("2026-07-14", "aerobic", 15), session("2026-07-15", "aerobic", 15)]
    result = arrange(p); checked.append(result)
    assert result["session"]["course_id"] == "aerobic-walk-20" and result["session"]["fitt_vp"]["progression"].startswith("increase")

    p = sample_payload(); p["today"]["readiness"] = "low"; p["recent_sessions"] = [session("2026-07-10", "aerobic", 110), session("2026-07-11", "strength", 20), session("2026-07-13", "strength", 20), session("2026-07-15", "aerobic", 40)]
    result = arrange(p); checked.append(result)
    assert result["decision"] in {"recovery", "rest"}

    p = sample_payload(); p["profile"]["goal"] = "basic_strength"; p["today"].update({"available_minutes": 45, "equipment": ["mat", "dumbbells", "foam_roller"]})
    result = arrange(p); checked.append(result)
    assert result["session"]["course_id"] == "home-dumbbell-strength-25"

    p = sample_payload(); p["profile"]["limitations"] = ["knee_sensitive"]
    result = arrange(p); checked.append(result)
    assert result["session"] is None or "knee_dominant" not in by_id[result["session"]["course_id"]]["risk_tags"]

    p = sample_payload(); p["profile"]["limitations"] = ["膝关节不适"]
    try:
        arrange(p)
    except InputError as exc:
        assert exc.field == "profile.limitations[0]"
    else:
        raise AssertionError("unknown limitations must fail closed")

    p = sample_payload(); unconfirmed = session("2026-07-15", "strength", 20); unconfirmed.pop("feedback_confirmed"); p["recent_sessions"] = [unconfirmed]
    try:
        arrange(p)
    except InputError as exc:
        assert exc.field == "recent_sessions[0].feedback_confirmed"
    else:
        raise AssertionError("unconfirmed sessions must not enter the ledger")

    for result in checked:
        if result["session"]:
            assert result["session"]["duration_minutes"] <= 45
            assert result["session"]["intensity"] in {"recovery", "light", "moderate"}
            assert result["shorter_option"]["duration_minutes"] < result["session"]["duration_minutes"]
            assert set(result["shorter_option"]["equipment"]).issubset(set(result["session"]["equipment"]))
    assert arrange(sample_payload()) == arrange(sample_payload())
    prepared = prepare(sample_payload())
    assert prepared["decision"] == "train" and prepared["prescription"]["modality"] == "strength"
    p = sample_payload(); p["today"]["pain"] = {"status": "sharp", "areas": ["knee"]}
    assert prepare(p)["decision"] == "defer"
    print("16 scenario checks passed")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--prepare", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0
    try:
        raw = json.load(sys.stdin)
        output = prepare(raw) if args.prepare else arrange(raw)
    except (json.JSONDecodeError, InputError) as exc:
        field = getattr(exc, "field", "$")
        output = {"error": {"code": "invalid_input", "field": field, "message": str(exc)}}
        json.dump(output, sys.stdout, ensure_ascii=False, indent=2)
        sys.stdout.write("\n")
        return 2
    json.dump(output, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
