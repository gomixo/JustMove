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
    return merged


def invoke_arranger(skill_dir: Path, payload: dict[str, Any]) -> dict[str, Any]:
    script = skill_dir / "scripts" / "arrange_workout.py"
    if not script.is_file():
        raise AdapterError("missing_skill", f"arranger not found: {script}")
    try:
        process = subprocess.run(
            [sys.executable, str(script)],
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


def record_feedback(data_dir: Path, feedback: Any) -> dict[str, Any]:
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

    planned_minutes = float(planned["duration_minutes"])
    ratio = min(float(actual) / planned_minutes, 1.0)
    fitt = planned["fitt_vp"]
    record = {
        "plan_id": plan_id,
        "date": plan_id,
        "course_id": planned["course_id"],
        "modality": fitt["type"],
        "duration_minutes": planned_minutes,
        "intensity": planned["intensity"],
        "completed_ratio": ratio,
        "session_rpe": float(rpe),
        "target_rpe": planned["target_session_rpe"],
        "muscle_groups": planned["muscle_groups"],
        "pain_response": pain,
        "difficult_movements": difficult,
        "feedback_confirmed": True,
    }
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
        assert record_feedback(data, feedback)["completed_ratio"] == 0.8
        record_feedback(data, feedback)
        assert len(read_json(data / "recent_sessions.json")) == 1
        missed = {"plan_id": day.isoformat(), "completed": False, "actual_duration_minutes": 0, "session_rpe": 0, "difficult_movements": [], "pain_response": "none"}
        assert record_feedback(data, missed)["completed_ratio"] == 0
        assert len(read_json(data / "recent_sessions.json")) == 1

        second_data = root / "second"
        atomic_write(second_data / "profile.json", read_json(data / "profile.json"))
        atomic_write(second_data / "recent_sessions.json", [])
        arrange(skill_dir, second_data, today, day)
        next_plan = arrange(skill_dir, second_data, today, date(2026, 7, 18))
        assert next_plan["previous_pending_unknown"] == "2026-07-17"
        assert read_json(second_data / "recent_sessions.json") == []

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
    parser.add_argument("command", nargs="?", choices=("check-in", "arrange", "feedback"), default="check-in")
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
        elif args.command == "arrange":
            json.dump(arrange(args.skill_dir, args.data_dir, json.load(sys.stdin), args.date), sys.stdout, ensure_ascii=False, indent=2)
            sys.stdout.write("\n")
        else:
            json.dump(record_feedback(args.data_dir, json.load(sys.stdin)), sys.stdout, ensure_ascii=False, indent=2)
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
