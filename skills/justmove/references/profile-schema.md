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

`recent_sessions` 只允许用户已确认的结果。新记录包含 `planned_content_ref`、`actual_content_ref`、`revision_count`，并保留 `course_id`、`modality`、时长、`completed_ratio`、session/target RPE、肌群、`pain_response` 和 `feedback_confirmed: true` 以兼容滚动账本。旧记录缺少通用引用时继续按本地旧格式读取。

## Hermes 准备与选课

`python scripts/hermes_adapter.py prepare` 从 stdin 接收 `today` 对象。`available_minutes`、`location`、`equipment` 可取 `profile.json` 的默认值；readiness、酸痛、疼痛和警示症状必须显式提供。输出安全决定、滚动七天上下文和 `prescription`，并把当天 pending 状态保存为 `draft`；此时尚未选课。

Agent 通过课程目录检查候选后调用 `select`：

```json
{
  "content_ref": {"source":"oppo_health","snapshot_id":"...","item_type":"session","item_id":"oppo-health:..."},
  "shorter_content_ref": null,
  "modality": "strength",
  "target_session_rpe": [3, 6],
  "reason": "符合当天力量方向、时间和器械条件"
}
```

`modality` 必须与 prepared prescription 一致；内容必须存在、可执行、时长不超过当天可用时间。重复调用 `select` 会增加 revision，并在 pending 中保留简短修订轨迹。`python scripts/hermes_adapter.py arrange` 保留为旧的本地课程直接编排路径。

## Hermes 训练反馈

```json
{
  "plan_id": "2026-07-17",
  "completed": true,
  "actual_duration_minutes": 25,
  "session_rpe": 5,
  "difficult_movements": [],
  "pain_response": "none",
  "actual_content_ref": null,
  "actual_modality": "strength"
}
```

`actual_content_ref` 省略或为 null 时使用计划课程；练了其他课程时必须传已通过目录确认的引用。adapter 按实际课程时长计算 `completed_ratio`，以 `plan_id` 覆盖重复反馈。只有明确反馈才写 `recent_sessions.json`；未回复的 pending 不进入滚动七天账本。

同一天多项训练用 `activities` 逐项记录：课程项传 `kind: "course"`、`content_ref`、`modality`、`actual_duration_minutes`，额外动作传 `kind: "exercise"`、`name`、`modality`，并可带 `reps`、`load_kg` 或 `duration_minutes`。当目录中的 OPPO 课程 modality 为 `unknown` 时，反馈中的明确 modality 会标记为 `modality_source: "user_reported"`；该兼容仅用于记录已发生的训练，不用于选课。

## 核心编排输出

- `decision`: `train | recovery | rest | defer`
- `weekly_context`: 滚动七天账本、目标和主要缺口
- `prescription`: `prepare` 输出的训练方向、时间、器械、状态和调整约束
- `session` 与 `shorter_option`: `select` 后的通用内容引用与 FITT-VP 训练；`rest/defer` 时为空
- `reasons`、`evidence`、`heuristics_applied`
- `feedback_request.fields`: 训练后应收集的字段

输入或状态文件无效时输出 `error` 对象并以状态码 2 退出；写入使用同目录临时文件加原子替换。
