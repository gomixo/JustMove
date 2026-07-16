# 输入输出契约

所有脚本使用 Python 3.10+ 标准库和 UTF-8 JSON。核心编排器无状态；Hermes adapter 把私人状态保存在 `~/.hermes/data/justmove/`。

## 核心编排输入

```json
{
  "as_of_date": "2026-07-17",
  "profile": {
    "age": 38,
    "population": "healthy_adult",
    "goal": "basic_strength",
    "experience": "regular",
    "screening": "cleared",
    "limitations": [],
    "limitations_notes": ""
  },
  "today": {
    "available_minutes": 30,
    "location": "home",
    "equipment": ["mat", "dumbbells", "foam_roller"],
    "readiness": "normal",
    "soreness": {"level": "mild", "areas": ["legs"]},
    "pain": {"status": "none", "areas": []},
    "warning_symptoms": []
  },
  "recent_sessions": []
}
```

主要枚举：

- `goal`: `general_fitness | basic_strength | general_conditioning`
- `experience`: `inactive | beginner | regular`
- `screening`: `cleared | unknown | follow_up_required`
- `location`: `home | gym | office | outdoors | travel`
- `readiness`: `very_low | low | normal | good`
- `soreness.level`: `none | mild | moderate | high`
- `pain.status`: `none | stable_mild | new | sharp | worsening | function_limiting`
- `pain.areas`: `knee | shoulder | low_back | wrist | ankle`
- `limitations`: `knee_sensitive | shoulder_sensitive | low_back_sensitive | wrist_sensitive | ankle_sensitive | balance_limited`

把人类描述保存在 `limitations_notes`，由 Agent 确认后转换为受控枚举。未知限制值必须报错，不得静默忽略。

`recent_sessions` 只允许用户已确认的结果。每条记录包含 `plan_id`、`date`、`course_id`、`modality`、计划时长、`completed_ratio`、session/target RPE、肌群、`pain_response` 和 `feedback_confirmed: true`。

## Hermes 当天状态

`python scripts/hermes_adapter.py arrange` 从 stdin 接收 `today` 对象。`available_minutes`、`location`、`equipment` 可取 `profile.json` 的默认值；readiness、酸痛、疼痛和警示症状必须显式提供。输出沿用核心编排结果，并增加日期形式的 `plan_id`。

## Hermes 训练反馈

```json
{
  "plan_id": "2026-07-17",
  "completed": true,
  "actual_duration_minutes": 25,
  "session_rpe": 5,
  "difficult_movements": [],
  "pain_response": "none"
}
```

adapter 按实际时长计算 `completed_ratio`，以 `plan_id` 覆盖重复反馈。只有明确反馈才写 `recent_sessions.json`；未回复的 pending 不进入滚动七天账本。

## 核心编排输出

- `decision`: `train | recovery | rest | defer`
- `weekly_context`: 滚动七天账本、目标和主要缺口
- `session` 与 `shorter_option`: FITT-VP 训练及严格更短方案；`rest/defer` 时为空
- `reasons`、`evidence`、`heuristics_applied`
- `feedback_request.fields`: 训练后应收集的字段

输入或状态文件无效时输出 `error` 对象并以状态码 2 退出；写入使用同目录临时文件加原子替换。
