# 输入输出契约

脚本使用 Python 3.10+ 标准库，从 stdin 接收一个 JSON 对象，向 stdout 输出一个 JSON 对象，不读写用户数据。日期使用 `YYYY-MM-DD`，session RPE 使用 0–10。

## 输入

```json
{
  "as_of_date": "2026-07-16",
  "profile": {"age": 34, "population": "healthy_adult", "goal": "general_fitness", "experience": "beginner", "screening": "cleared", "limitations": []},
  "today": {"available_minutes": 20, "location": "home", "equipment": ["mat"], "readiness": "normal", "soreness": {"level": "mild", "areas": ["legs"]}, "pain": {"status": "none", "areas": []}, "warning_symptoms": []},
  "recent_sessions": []
}
```

枚举：

- `population`: `healthy_adult`
- `goal`: `general_fitness | basic_strength | general_conditioning`
- `experience`: `inactive | beginner | regular`
- `screening`: `cleared | unknown | follow_up_required`
- `location`: `home | gym | office | outdoors | travel`
- `readiness`: `very_low | low | normal | good`
- `soreness.level`: `none | mild | moderate | high`
- `pain.status`: `none | stable_mild | new | sharp | worsening | function_limiting`

每条 `recent_sessions` 可包含：`date`、`course_id`、`modality`、`duration_minutes`、`intensity`、`completed_ratio`、`session_rpe`、`target_rpe`、`muscle_groups` 和 `pain_response`。`pain_response` 为 `none | unchanged | improved | worsened | new`。

## 输出

- `decision`: `train | recovery | rest | defer`
- `weekly_context`: 滚动七天中等强度等价分钟、力量训练天数、目标和主要缺口
- `session`: FITT-VP 剂量、课程与训练区块；`rest/defer` 时为 `null`
- `shorter_option`: 时长严格更短、器械要求不增加的版本；`rest/defer` 时可为 `null`
- `reasons`: 本次推荐原因
- `evidence`: 所用权威依据标签
- `heuristics_applied`: 产品启发式及其效果
- `feedback_request.fields`: 下次编排前应收集的反馈字段

`defer` 不包含训练课程。输入无效时输出 `{"error":{"code","field","message"}}` 并以状态码 2 退出；同一合法输入始终产生同一输出。
