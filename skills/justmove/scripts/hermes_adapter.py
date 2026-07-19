#!/usr/bin/env python3
"""Hermes state adapter for JustMove. No command means the Cron check-in."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path
from typing import Any


class AdapterError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def default_skill_dir() -> Path:
    local = Path(__file__).resolve().parent.parent
    if (local / "scripts" / "arrange_workout.py").is_file():
        return local
    return Path.home() / ".hermes" / "skills" / "justmove"


def read_json(path: Path, default: Any = None, *, required: bool = False) -> Any:
    if not path.exists():
        if required:
            raise AdapterError("missing_state", f"missing state file: {path}")
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise AdapterError("invalid_state", f"cannot read {path}: {exc}") from exc


def atomic_write(path: Path, value: Any) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False, newline="\n") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            temp_path = Path(handle.name)
        os.replace(temp_path, path)
        if os.name != "nt":
            path.parent.chmod(0o700)
            path.chmod(0o600)
    except OSError as exc:
        if temp_path:
            temp_path.unlink(missing_ok=True)
        raise AdapterError("write_failed", f"cannot write {path}: {exc}") from exc


def migrate(skill_dir: Path, data_dir: Path) -> None:
    profile_path = data_dir / "profile.json"
    if not profile_path.exists():
        legacy_profile = skill_dir / "user_profile.json"
        profile = read_json(legacy_profile, required=True)
        if not isinstance(profile, dict) or not isinstance(profile.get("profile"), dict):
            raise AdapterError("invalid_state", f"invalid profile structure: {legacy_profile}")
        atomic_write(profile_path, {"profile": profile["profile"], "defaults": profile.get("defaults", {})})

    history_path = data_dir / "recent_sessions.json"
    if not history_path.exists():
        legacy_history = skill_dir / "recent_sessions.json"
        if legacy_history.exists():
            legacy = read_json(legacy_history, required=True)
            if not isinstance(legacy, list):
                raise AdapterError("invalid_state", f"legacy history must be an array: {legacy_history}")
            atomic_write(data_dir / "legacy_sessions.json", legacy)
        atomic_write(history_path, [])


def load_state(skill_dir: Path, data_dir: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    migrate(skill_dir, data_dir)
    profile = read_json(data_dir / "profile.json", required=True)
    history = read_json(data_dir / "recent_sessions.json", required=True)
    if not isinstance(profile, dict) or not isinstance(profile.get("profile"), dict):
        raise AdapterError("invalid_state", "profile.json must contain profile and optional defaults objects")
    if not isinstance(profile.get("defaults", {}), dict) or not isinstance(history, list):
        raise AdapterError("invalid_state", "defaults must be an object and recent_sessions must be an array")
    return profile, history


def check_in(skill_dir: Path, data_dir: Path, today: date) -> str:
    profile, _ = load_state(skill_dir, data_dir)
    defaults = profile.get("defaults", {})
    equipment = "、".join(defaults.get("equipment", [])) or "无器械"
    pending = read_json(data_dir / "pending_plan.json")
    unknown = ""
    if isinstance(pending, dict) and pending.get("plan_id") != today.isoformat() and pending.get("feedback_status") != "confirmed":
        unknown = f"\n上一份计划（{pending.get('plan_id', '日期未知')}）尚未收到反馈，将保持为未知，不计入训练历史。"
    return (
        f"JustMove 今日状态确认（{today.isoformat()}）\n"
        f"默认：{defaults.get('available_minutes', '未设置')} 分钟，{defaults.get('location', '未设置')}，器械：{equipment}。\n"
        "请回复：今天可用时间、地点、精力（很低/低/正常/好）、酸痛部位与程度，以及是否有疼痛或警示症状。"
        f"{unknown}"
    )


def validate_today(today: Any, defaults: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(today, dict):
        raise AdapterError("invalid_input", "today input must be a JSON object")
    merged = dict(today)
    for key in ("available_minutes", "location", "equipment"):
        if key not in merged and key in defaults:
            merged[key] = defaults[key]
    for key in ("available_minutes", "location", "equipment", "readiness", "soreness", "pain", "warning_symptoms"):
        if key not in merged:
            raise AdapterError("invalid_input", f"today.{key} is required; readiness and symptoms are never assumed")
    for path, parent, key in (("today.soreness.level", merged["soreness"], "level"), ("today.soreness.areas", merged["soreness"], "areas"), ("today.pain.status", merged["pain"], "status"), ("today.pain.areas", merged["pain"], "areas")):
        if not isinstance(parent, dict) or key not in parent:
            raise AdapterError("invalid_input", f"{path} is required; status is never inferred")
    return merged


def invoke_arranger(skill_dir: Path, payload: dict[str, Any], *, prepare: bool = False) -> dict[str, Any]:
    script = skill_dir / "scripts" / "arrange_workout.py"
    if not script.is_file():
        raise AdapterError("missing_skill", f"arranger not found: {script}")
    try:
        process = subprocess.run(
            [sys.executable, str(script), *(["--prepare"] if prepare else [])],
            input=json.dumps(payload, ensure_ascii=False),
            text=True,
            encoding="utf-8",
            capture_output=True,
            timeout=30,
            check=False,
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise AdapterError("arranger_failed", f"cannot run arranger: {exc}") from exc
    try:
        output = json.loads(process.stdout)
    except json.JSONDecodeError as exc:
        raise AdapterError("arranger_failed", f"arranger returned invalid JSON: {process.stderr.strip()}") from exc
    if process.returncode or "error" in output:
        raise AdapterError("arranger_failed", json.dumps(output.get("error", output), ensure_ascii=False))
    return output


def invoke_catalog(skill_dir: Path, command: str, payload: dict[str, Any]) -> dict[str, Any]:
    script = skill_dir / "scripts" / "course_catalog.py"
    try:
        process = subprocess.run(
            [sys.executable, str(script), command], input=json.dumps(payload, ensure_ascii=False),
            text=True, encoding="utf-8", capture_output=True, timeout=30, check=False,
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )
        output = json.loads(process.stdout)
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError) as exc:
        raise AdapterError("catalog_failed", f"catalog request failed: {exc}") from exc
    if process.returncode or "error" in output:
        raise AdapterError("catalog_failed", json.dumps(output.get("error", output), ensure_ascii=False))
    return output


def arrange(skill_dir: Path, data_dir: Path, today_input: Any, today: date) -> dict[str, Any]:
    profile, history = load_state(skill_dir, data_dir)
    today_state = validate_today(today_input, profile.get("defaults", {}))
    old_pending = read_json(data_dir / "pending_plan.json")
    result = invoke_arranger(skill_dir, {
        "as_of_date": today.isoformat(),
        "profile": profile["profile"],
        "today": today_state,
        "recent_sessions": history,
    })
    result["plan_id"] = today.isoformat()
    if isinstance(old_pending, dict) and old_pending.get("plan_id") != result["plan_id"] and old_pending.get("feedback_status") != "confirmed":
        result["previous_pending_unknown"] = old_pending.get("plan_id")
    atomic_write(data_dir / "pending_plan.json", {
        "plan_id": result["plan_id"],
        "feedback_status": "pending" if result.get("session") else "not_required",
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "today": today_state,
        "result": result,
    })
    return result


def prepare_plan(skill_dir: Path, data_dir: Path, today_input: Any, today: date) -> dict[str, Any]:
    profile, history = load_state(skill_dir, data_dir)
    today_state = validate_today(today_input, profile.get("defaults", {}))
    old_pending = read_json(data_dir / "pending_plan.json")
    result = invoke_arranger(skill_dir, {
        "as_of_date": today.isoformat(), "profile": profile["profile"], "today": today_state, "recent_sessions": history,
    }, prepare=True)
    result["plan_id"] = today.isoformat()
    if isinstance(old_pending, dict) and old_pending.get("plan_id") != result["plan_id"] and old_pending.get("feedback_status") != "confirmed":
        result["previous_pending_unknown"] = old_pending.get("plan_id")
    if not result.get("prescription"):
        return result
    prior_revision = int(old_pending.get("revision", 0)) if isinstance(old_pending, dict) and old_pending.get("plan_id") == result["plan_id"] else 0
    prior_revisions = old_pending.get("revisions", []) if isinstance(old_pending, dict) and old_pending.get("plan_id") == result["plan_id"] else []
    atomic_write(data_dir / "pending_plan.json", {
        "plan_id": result["plan_id"],
        "feedback_status": "draft" if result.get("prescription") else "not_required",
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "today": today_state,
        "result": result,
        "revision": prior_revision,
        "revisions": prior_revisions,
    })
    return result


def require_content_ref(value: Any, field: str = "content_ref") -> dict[str, str]:
    if not isinstance(value, dict) or not all(isinstance(value.get(key), str) and value[key] for key in ("source", "snapshot_id", "item_type", "item_id")):
        raise AdapterError("invalid_input", f"{field} requires source, snapshot_id, item_type and item_id")
    return value


def selection_view(item: dict[str, Any], modality: str, target_rpe: list[Any]) -> dict[str, Any]:
    native = item.get("native", {})
    source_fields = item.get("source_fields", {})
    return {
        "content_ref": item["ref"],
        "course_id": item["ref"]["item_id"],
        "title": item["title"],
        "duration_minutes": item.get("duration_minutes"),
        "intensity": item.get("difficulty") or "unknown",
        "target_session_rpe": target_rpe,
        "muscle_groups": item.get("standard_fields", {}).get("muscle_groups", native.get("muscle_groups", [])),
        "equipment": item.get("standard_fields", {}).get("equipment", source_fields.get("equipment", source_fields.get("preparation", []))),
        "source_locator": source_fields.get("source_locator"),
        "fitt_vp": {
            "frequency": "由滚动七天账本决定", "intensity": {"level": item.get("difficulty"), "session_rpe": target_rpe},
            "time_minutes": item.get("duration_minutes"), "type": modality,
            "volume": "本次课程时长", "progression": "由确认反馈决定",
        },
    }


def select_content(skill_dir: Path, data_dir: Path, selection: Any) -> dict[str, Any]:
    if not isinstance(selection, dict):
        raise AdapterError("invalid_input", "selection must be an object")
    pending_path = data_dir / "pending_plan.json"
    pending = read_json(pending_path, required=True)
    if not isinstance(pending, dict) or pending.get("feedback_status") not in {"draft", "pending"}:
        raise AdapterError("invalid_state", "prepare a draft before selecting content")
    result = pending.get("result")
    prescription = result.get("prescription") if isinstance(result, dict) else None
    if not isinstance(prescription, dict):
        raise AdapterError("invalid_state", "pending plan has no prescription")
    modality = selection.get("modality")
    if modality != prescription.get("modality"):
        raise AdapterError("invalid_input", f"modality must match prepared prescription: {prescription.get('modality')}")
    target_rpe = selection.get("target_session_rpe")
    if not isinstance(target_rpe, list) or len(target_rpe) != 2 or not all(isinstance(item, (int, float)) and not isinstance(item, bool) for item in target_rpe) or not 0 <= target_rpe[0] <= target_rpe[1] <= 10:
        raise AdapterError("invalid_input", "target_session_rpe must be an ordered [minimum, maximum] from 0 to 10")
    reason = selection.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        raise AdapterError("invalid_input", "selection reason is required")
    refs = [require_content_ref(selection.get("content_ref"))]
    if selection.get("shorter_content_ref") is not None:
        refs.append(require_content_ref(selection["shorter_content_ref"], "shorter_content_ref"))
    items = invoke_catalog(skill_dir, "get", {"refs": refs})["items"]
    for item in items:
        if item.get("item_type") not in {"session", "lesson", "routine"}:
            raise AdapterError("invalid_input", "series cannot be selected as an executable session")
        duration = item.get("duration_minutes")
        if not isinstance(duration, (int, float)) or duration <= 0:
            raise AdapterError("invalid_input", "selected content must have a positive duration")
        if duration > pending.get("today", {}).get("available_minutes", 0):
            raise AdapterError("invalid_input", "selected content exceeds today's available time")
        fields = item.get("standard_fields", {})
        if fields.get("modality") != modality:
            raise AdapterError("invalid_input", "selected content modality does not match its verified catalog metadata")
        if set(fields.get("muscle_groups", [])) & set(prescription.get("excluded_muscle_groups", [])) or (prescription.get("excluded_muscle_groups") and "full_body" in fields.get("muscle_groups", [])):
            raise AdapterError("invalid_input", "selected content loads an excluded muscle group")
        if not set(fields.get("equipment", [])).issubset(set(pending.get("today", {}).get("equipment", []))):
            raise AdapterError("invalid_input", "selected content requires unavailable equipment")
        if target_rpe[1] > prescription.get("target_rpe_max", 10):
            raise AdapterError("invalid_input", "target_session_rpe exceeds the prepared safety limit")
    session = selection_view(items[0], modality, target_rpe)
    shorter = selection_view(items[1], modality, target_rpe) if len(items) == 2 else None
    if shorter and shorter["duration_minutes"] >= session["duration_minutes"]:
        raise AdapterError("invalid_input", "shorter content must be strictly shorter")
    revision = int(pending.get("revision", 0)) + 1
    pending.setdefault("revisions", []).append({
        "revision": revision, "content_ref": session["content_ref"],
        "changed_at": datetime.now().astimezone().isoformat(timespec="seconds"), "reason": reason.strip(),
    })
    result["session"] = session
    result["shorter_option"] = shorter
    result["selection_reason"] = reason.strip()
    result["revision"] = revision
    result["feedback_request"] = {"required": True, "fields": ["completed", "actual_duration_minutes", "session_rpe", "difficult_movements", "pain_response"]}
    pending["revision"] = revision
    pending["feedback_status"] = "pending"
    pending["result"] = result
    atomic_write(pending_path, pending)
    return {**result, "plan_id": pending["plan_id"]}


def record_feedback(skill_dir: Path, data_dir: Path, feedback: Any) -> dict[str, Any]:
    if not isinstance(feedback, dict):
        raise AdapterError("invalid_input", "feedback must be a JSON object")
    pending_path = data_dir / "pending_plan.json"
    pending = read_json(pending_path, required=True)
    if not isinstance(pending, dict) or not isinstance(pending.get("result"), dict):
        raise AdapterError("invalid_state", "pending_plan.json has an invalid structure")
    plan_id = feedback.get("plan_id", pending.get("plan_id"))
    if plan_id != pending.get("plan_id"):
        raise AdapterError("plan_mismatch", "feedback plan_id does not match the current pending plan")
    planned = pending["result"].get("session")
    if not isinstance(planned, dict):
        raise AdapterError("no_training", "the pending decision has no training session to confirm")

    completed = feedback.get("completed")
    actual = feedback.get("actual_duration_minutes")
    rpe = feedback.get("session_rpe")
    difficult = feedback.get("difficult_movements")
    pain = feedback.get("pain_response")
    if not isinstance(completed, bool):
        raise AdapterError("invalid_input", "completed must be true or false")
    if not isinstance(actual, (int, float)) or isinstance(actual, bool) or actual < 0:
        raise AdapterError("invalid_input", "actual_duration_minutes must be non-negative")
    if completed and actual == 0:
        raise AdapterError("invalid_input", "completed=true requires actual_duration_minutes greater than zero")
    if not isinstance(rpe, (int, float)) or isinstance(rpe, bool) or not 0 <= rpe <= 10:
        raise AdapterError("invalid_input", "session_rpe must be from 0 to 10")
    if not isinstance(difficult, list) or not all(isinstance(item, str) for item in difficult):
        raise AdapterError("invalid_input", "difficult_movements must contain only strings")
    if pain not in {"none", "unchanged", "improved", "worsened", "new"}:
        raise AdapterError("invalid_input", "pain_response is invalid")

    activities = feedback.get("activities")
    if activities is not None:
        if not isinstance(activities, list) or not activities:
            raise AdapterError("invalid_input", "activities must be a non-empty array")
        normalized = []
        for index, activity in enumerate(activities):
            if not isinstance(activity, dict) or activity.get("kind") not in {"course", "exercise"}:
                raise AdapterError("invalid_input", f"activities[{index}] requires kind course or exercise")
            item = dict(activity)
            if item["kind"] == "course":
                ref = require_content_ref(item.get("content_ref"), f"activities[{index}].content_ref")
                catalog_item = invoke_catalog(skill_dir, "get", {"refs": [ref]})["items"][0]
                catalog_modality = catalog_item.get("standard_fields", {}).get("modality")
                if ref["source"] == "oppo_health" and catalog_modality == "unknown" and item.get("modality") in {"aerobic", "strength", "mobility", "recovery"}:
                    item["modality_source"] = "user_reported"
                elif item.get("modality") != catalog_modality:
                    raise AdapterError("invalid_input", f"activities[{index}] needs verified modality")
                else:
                    item["modality_source"] = "catalog"
                if not isinstance(item.get("actual_duration_minutes"), (int, float)) or isinstance(item["actual_duration_minutes"], bool) or item["actual_duration_minutes"] < 0:
                    raise AdapterError("invalid_input", f"activities[{index}] needs verified modality and non-negative actual_duration_minutes")
                item.update(content_ref=ref, muscle_groups=catalog_item.get("standard_fields", {}).get("muscle_groups", []))
            else:
                if not isinstance(item.get("name"), str) or not item["name"].strip() or item.get("modality") not in {"aerobic", "strength", "mobility", "recovery"}:
                    raise AdapterError("invalid_input", f"activities[{index}] exercise needs name and modality")
            for field in ("reps", "load_kg", "duration_minutes"):
                if field in item and (not isinstance(item[field], (int, float)) or isinstance(item[field], bool) or item[field] < 0):
                    raise AdapterError("invalid_input", f"activities[{index}].{field} must be non-negative")
            normalized.append(item)
        actual = sum(float(item.get("actual_duration_minutes", item.get("duration_minutes", 0))) for item in normalized)
    else:
        normalized = None
    planned_ref = planned.get("content_ref")
    actual_ref = feedback.get("actual_content_ref") or planned_ref
    actual_item = None
    if actual_ref is not None:
        actual_ref = require_content_ref(actual_ref, "actual_content_ref")
        actual_item = invoke_catalog(skill_dir, "get", {"refs": [actual_ref]})["items"][0]
    planned_minutes = float(actual_item.get("duration_minutes") if actual_item else planned["duration_minutes"])
    ratio = min(float(actual) / planned_minutes, 1.0)
    fitt = planned["fitt_vp"]
    modality = feedback.get("actual_modality", fitt["type"])
    if modality not in {"aerobic", "strength", "mobility", "recovery"}:
        raise AdapterError("invalid_input", "actual_modality is invalid")
    record = {
        "plan_id": plan_id,
        "date": plan_id,
        "course_id": actual_ref["item_id"] if actual_ref else planned["course_id"],
        "title": actual_item.get("title") if actual_item else planned.get("title"),
        "planned_content_ref": planned_ref,
        "actual_content_ref": actual_ref,
        "modality": modality if normalized is None else ("strength" if any(item["modality"] == "strength" for item in normalized) else normalized[0]["modality"]),
        "duration_minutes": planned_minutes,
        "total_duration_minutes": actual if normalized is not None else planned_minutes * ratio,
        "intensity": planned["intensity"],
        "completed_ratio": ratio,
        "session_rpe": float(rpe),
        "target_rpe": planned["target_session_rpe"],
        "muscle_groups": list(dict.fromkeys(group for item in normalized or [planned] for group in item.get("muscle_groups", []))),
        "pain_response": pain,
        "difficult_movements": difficult,
        "revision_count": int(pending.get("revision", 0)),
        "feedback_confirmed": True,
    }
    if normalized is not None:
        record["activities"] = normalized
    history_path = data_dir / "recent_sessions.json"
    history = read_json(history_path, required=True)
    if not isinstance(history, list):
        raise AdapterError("invalid_state", "recent_sessions.json must be an array")
    history = [item for item in history if isinstance(item, dict) and item.get("plan_id") != plan_id]
    history.append(record)
    history.sort(key=lambda item: (item.get("date", ""), item.get("plan_id", "")))
    atomic_write(history_path, history)
    pending["feedback_status"] = "confirmed"
    pending["confirmed_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    atomic_write(pending_path, pending)
    return {"status": "recorded", "plan_id": plan_id, "completed_ratio": ratio}


def self_test(skill_dir: Path) -> None:
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        legacy_skill = root / "legacy-skill"
        legacy_data = root / "legacy-data"
        atomic_write(legacy_skill / "user_profile.json", {
            "as_of_date": "2026-07-16",
            "profile": {"age": 38},
            "defaults": {},
        })
        atomic_write(legacy_skill / "recent_sessions.json", [{"completed_ratio": 0}])
        migrate(legacy_skill, legacy_data)
        assert read_json(legacy_data / "recent_sessions.json") == []
        assert read_json(legacy_data / "legacy_sessions.json") == [{"completed_ratio": 0}]

        data = root / "data"
        atomic_write(data / "profile.json", {
            "profile": {"age": 38, "population": "healthy_adult", "goal": "basic_strength", "experience": "regular", "screening": "cleared", "limitations": [], "limitations_notes": ""},
            "defaults": {"available_minutes": 45, "location": "home", "equipment": ["mat", "dumbbells", "foam_roller"]},
        })
        atomic_write(data / "recent_sessions.json", [])
        day = date(2026, 7, 17)
        assert "请回复" in check_in(skill_dir, data, day)
        assert read_json(data / "recent_sessions.json") == []
        today = {"readiness": "normal", "soreness": {"level": "none", "areas": []}, "pain": {"status": "none", "areas": []}, "warning_symptoms": []}
        plan = arrange(skill_dir, data, today, day)
        assert plan["session"]["course_id"] == "home-dumbbell-strength-25"
        assert read_json(data / "recent_sessions.json") == []
        feedback = {"plan_id": day.isoformat(), "completed": True, "actual_duration_minutes": 20, "session_rpe": 5, "difficult_movements": [], "pain_response": "none"}
        assert record_feedback(skill_dir, data, feedback)["completed_ratio"] == 0.8
        record_feedback(skill_dir, data, feedback)
        assert len(read_json(data / "recent_sessions.json")) == 1
        missed = {"plan_id": day.isoformat(), "completed": False, "actual_duration_minutes": 0, "session_rpe": 0, "difficult_movements": [], "pain_response": "none"}
        assert record_feedback(skill_dir, data, missed)["completed_ratio"] == 0
        assert len(read_json(data / "recent_sessions.json")) == 1

        second_data = root / "second"
        atomic_write(second_data / "profile.json", read_json(data / "profile.json"))
        atomic_write(second_data / "recent_sessions.json", [])
        arrange(skill_dir, second_data, today, day)
        next_plan = arrange(skill_dir, second_data, today, date(2026, 7, 18))
        assert next_plan["previous_pending_unknown"] == "2026-07-17"
        assert read_json(second_data / "recent_sessions.json") == []

        draft_data = root / "draft"
        atomic_write(draft_data / "profile.json", read_json(data / "profile.json"))
        atomic_write(draft_data / "recent_sessions.json", [])
        draft = prepare_plan(skill_dir, draft_data, today, day)
        assert draft["prescription"]["modality"] == "strength"
        reference = invoke_catalog(skill_dir, "search", {
            "sources": ["bilibili_cheese"], "item_types": ["reference"], "limit_per_source": 1,
        })["results_by_source"]["bilibili_cheese"]["results"][0]
        try:
            select_content(skill_dir, draft_data, {
                "content_ref": reference["ref"], "modality": "strength", "target_session_rpe": [3, 6],
                "reason": "must not accept reference material as a workout",
            })
        except AdapterError as exc:
            assert exc.code == "invalid_input"
        else:
            raise AssertionError("reference material must not be executable")
        catalog = invoke_catalog(skill_dir, "search", {
            "sources": ["local"], "source_filters": {"local": {"modality": ["strength"], "max_duration_minutes": 45}}, "limit_per_source": 2,
        })
        hits = catalog["results_by_source"]["local"]["results"]
        selected = select_content(skill_dir, draft_data, {
            "content_ref": hits[0]["ref"], "modality": "strength", "target_session_rpe": [3, 6], "reason": "matches prepared strength dose",
        })
        assert selected["revision"] == 1 and selected["session"]["content_ref"] == hits[0]["ref"]
        revised = select_content(skill_dir, draft_data, {
            "content_ref": hits[1]["ref"], "modality": "strength", "target_session_rpe": [3, 6], "reason": "user requested another course",
        })
        assert revised["revision"] == 2 and len(read_json(draft_data / "pending_plan.json")["revisions"]) == 2
        confirmed = record_feedback(skill_dir, draft_data, {
            "completed": True, "actual_content_ref": hits[0]["ref"],
            "actual_duration_minutes": hits[0]["duration_minutes"], "session_rpe": 5,
            "difficult_movements": [], "pain_response": "none",
        })
        recorded = read_json(draft_data / "recent_sessions.json")[0]
        assert confirmed["completed_ratio"] == 1 and recorded["revision_count"] == 2
        assert recorded["planned_content_ref"] == hits[1]["ref"] and recorded["actual_content_ref"] == hits[0]["ref"]

        multi_data = root / "multi"
        atomic_write(multi_data / "profile.json", read_json(data / "profile.json"))
        atomic_write(multi_data / "recent_sessions.json", [])
        prepare_plan(skill_dir, multi_data, today, day)
        select_content(skill_dir, multi_data, {"content_ref": hits[0]["ref"], "modality": "strength", "target_session_rpe": [3, 6], "reason": "verified course"})
        record_feedback(skill_dir, multi_data, {
            "completed": True, "actual_duration_minutes": hits[0]["duration_minutes"], "session_rpe": 4, "difficult_movements": [], "pain_response": "none",
            "activities": [
                {"kind": "course", "content_ref": hits[0]["ref"], "modality": "strength", "actual_duration_minutes": 12, "load_kg": 6},
                {"kind": "exercise", "name": "俯卧撑", "modality": "strength", "reps": 25},
            ],
        })
        multi = read_json(multi_data / "recent_sessions.json")[0]
        assert len(multi["activities"]) == 2 and multi["total_duration_minutes"] == 12 and multi["activities"][1]["reps"] == 25

        oppo = invoke_catalog(skill_dir, "search", {
            "query": "哑铃背部训练初级", "sources": ["oppo_health"], "limit_per_source": 1,
        })["results_by_source"]["oppo_health"]["results"][0]
        record_feedback(skill_dir, multi_data, {
            "completed": True, "actual_duration_minutes": 16, "session_rpe": 4, "difficult_movements": [], "pain_response": "none",
            "activities": [{"kind": "course", "content_ref": oppo["ref"], "modality": "strength", "actual_duration_minutes": 16, "load_kg": 6}],
        })
        oppo_activity = read_json(multi_data / "recent_sessions.json")[0]["activities"][0]
        assert oppo_activity["modality_source"] == "user_reported" and oppo_activity["load_kg"] == 6

        broken = data / "profile.json"
        original = "{broken"
        broken.write_text(original, encoding="utf-8")
        try:
            arrange(skill_dir, data, today, day)
        except AdapterError as exc:
            assert exc.code == "invalid_state" and broken.read_text(encoding="utf-8") == original
        else:
            raise AssertionError("corrupt profile must fail without overwrite")
    print("Hermes adapter checks passed")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", nargs="?", choices=("check-in", "prepare", "select", "arrange", "feedback"), default="check-in")
    parser.add_argument("--data-dir", type=Path, default=Path.home() / ".hermes" / "data" / "justmove")
    parser.add_argument("--skill-dir", type=Path, default=default_skill_dir())
    parser.add_argument("--date", type=date.fromisoformat, default=date.today())
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    try:
        if args.self_test:
            self_test(args.skill_dir)
        elif args.command == "check-in":
            print(check_in(args.skill_dir, args.data_dir, args.date))
        elif args.command == "prepare":
            json.dump(prepare_plan(args.skill_dir, args.data_dir, json.load(sys.stdin), args.date), sys.stdout, ensure_ascii=False, indent=2)
            sys.stdout.write("\n")
        elif args.command == "select":
            json.dump(select_content(args.skill_dir, args.data_dir, json.load(sys.stdin)), sys.stdout, ensure_ascii=False, indent=2)
            sys.stdout.write("\n")
        elif args.command == "arrange":
            json.dump(arrange(args.skill_dir, args.data_dir, json.load(sys.stdin), args.date), sys.stdout, ensure_ascii=False, indent=2)
            sys.stdout.write("\n")
        else:
            json.dump(record_feedback(args.skill_dir, args.data_dir, json.load(sys.stdin)), sys.stdout, ensure_ascii=False, indent=2)
            sys.stdout.write("\n")
        return 0
    except (AdapterError, json.JSONDecodeError, OSError) as exc:
        code = getattr(exc, "code", "invalid_input")
        if args.command == "check-in" and not args.self_test:
            print(f"JustMove 状态读取失败：{exc}")
        else:
            json.dump({"error": {"code": code, "message": str(exc)}}, sys.stdout, ensure_ascii=False, indent=2)
            sys.stdout.write("\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
