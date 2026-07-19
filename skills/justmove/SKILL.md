---
name: justmove
description: 基于用户档案、已确认训练历史、当天状态和多来源课程目录，生成安全、可解释且容易完成的训练、恢复或休息安排。用于查询 OPPO 或其他课程库、安排或调整当天课程、处理计划外实际训练、记录完成情况、session RPE 与疼痛反馈；不用于医疗诊断、伤病康复或特殊人群运动处方。
---

# JustMove

把科学训练原则转成今天能执行的一次行动。原始课程快照只读；核心剂量逻辑无状态；仅在 Hermes adapter 中管理私人档案、pending 计划、修订和已确认历史。

## 处理每日状态

1. 阅读 [references/profile-schema.md](references/profile-schema.md)。收集当天 readiness、酸痛、疼痛和警示症状；不得猜测这些字段。
2. 将当天状态 JSON 通过 stdin 传给 `python scripts/hermes_adapter.py prepare`。时间、地点和器械可以使用档案默认值。
3. 若 `decision` 为 `defer` 或 `rest`，原样说明原因，不得补充训练课程。
4. 调用 `python scripts/course_catalog.py search` 获取少量候选；用户指定腹肌课程时检索 `bilibili_cheese`，一般请求仍以 OPPO 优先、本地课程兜底。不要直接读取完整快照。
5. 对最终 1–3 个候选调用 `course_catalog.py get`。OPPO 检查适用人群、禁忌、器械和身体反应；B 站课程若为 `title_only`，不得把标题标签解释成动作、力量/有氧占比、每课器械或风险信息。缺少这些信息会影响安全选择时换候选或询问用户，不得猜测。
6. 将选定引用、处方要求和理由通过 stdin 传给 `python scripts/hermes_adapter.py select`。只有 `session | lesson | routine` 可执行；`series` 必须先调用 `children` 选择具体课节，`reference` 只能阅读。
7. 呈现决定、原因、剂量、课程和严格更短的方案。此时只保存 pending，不视为已完成。

目录命令、请求和响应契约见 [references/catalog-schema.md](references/catalog-schema.md)。

## 调整当天方案

重新搜索、检查详情并再次调用 `select`。adapter 自动增加 `revision` 并保留课程引用、时间和简短变更原因；不要直接编辑 pending 文件。

## 记录训练反馈

1. 收集是否完成、实际时长、session RPE、困难动作和疼痛变化。
2. 若实际练了另一门课，先通过目录搜索解析并确认唯一引用，在反馈中传 `actual_content_ref`；多个同名结果必须询问用户。
3. 同一天完成多门课程或额外动作时传 `activities`；OPPO 课程目录的 modality 为 `unknown` 时，只能采用用户明确报告的实际 modality，并保留 `modality_source: user_reported`。
4. 将反馈 JSON 通过 stdin 传给 `python scripts/hermes_adapter.py feedback`。
5. 只有 adapter 返回 `recorded` 后，才把该计划视为训练历史。未回复只表示未知，不得写入 `completed_ratio: 0`。

## 直接调用

`scripts/arrange_workout.py` 始终从 stdin 接收完整契约 JSON：使用 `--prepare` 时只获取剂量处方，不带 `--prepare` 时使用本地课程库直接编排。需要基于 Hermes 用户档案和历史直接编排时，将当天状态 JSON 通过 stdin 传给 `python scripts/hermes_adapter.py arrange`。

## Hermes Cron

将 `scripts/hermes_adapter.py` 复制为 `~/.hermes/scripts/justmove_daily.py` 并设置执行权限。无参数运行只发送状态问询，不生成计划或训练记录；保留 `no_agent` 模式，让正常聊天中的 Agent 处理用户回复。

首次运行会把旧的 Skill 根目录 `user_profile.json` 迁移到 `~/.hermes/data/justmove/profile.json`，并隔离旧训练记录。若没有旧档案，先按数据契约询问用户并创建 `profile.json`，不要虚构档案字段。

## 表达与边界

- 强调少量完成优于完全放弃，不把周指南变成当天补量任务。
- 使用 session RPE 和 talk test；力量训练不鼓励力竭。
- 将普通酸痛与疼痛分开，不提供诊断。
- 解释科学依据时阅读 [references/evidence-model.md](references/evidence-model.md)；课程只通过目录脚本检索，禁止把完整课程快照加载进上下文。
- 仅服务 18–64 岁、以通用体能和基础力量为目标的健康成人。筛查未通过、警示症状或异常疼痛必须 `defer`。
