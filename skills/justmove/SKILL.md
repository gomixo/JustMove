---
name: justmove
description: 基于用户档案、已确认训练历史和当天实际状态，生成安全、可解释且容易完成的训练、恢复或休息安排。用于用户询问今天练什么、是否该休息、如何缩短训练、出差或疲劳时怎样调整，也用于回复每日状态问询、记录训练完成情况、session RPE 与疼痛反馈；不用于医疗诊断、伤病康复或特殊人群运动处方。
---

# JustMove

把科学训练原则转成今天能执行的一次行动。保持核心编排器无状态；仅在 Hermes adapter 中管理私人档案、pending 计划和已确认历史。

## 处理每日状态

1. 阅读 [references/profile-schema.md](references/profile-schema.md)。收集当天 readiness、酸痛、疼痛和警示症状；不得猜测这些字段。
2. 将当天状态 JSON 通过 stdin 传给 `python scripts/hermes_adapter.py arrange`。时间、地点和器械可以使用档案默认值。
3. 若 `decision` 为 `defer`，原样说明原因，不得补充训练课程。
4. 否则呈现决定、原因、FITT-VP 剂量、课程内容和严格更短的方案。此时只保存 pending，不视为已完成。

## 记录训练反馈

1. 收集是否完成、实际时长、session RPE、困难动作和疼痛变化。
2. 将反馈 JSON 通过 stdin 传给 `python scripts/hermes_adapter.py feedback`。
3. 只有 adapter 返回 `recorded` 后，才把该计划视为训练历史。未回复只表示未知，不得写入 `completed_ratio: 0`。

## 直接调用

不使用 Hermes 状态层时，将完整契约 JSON 传给 `python scripts/arrange_workout.py`。调用方只传入用户已确认的训练历史。

## Hermes Cron

将 `scripts/hermes_adapter.py` 复制为 `~/.hermes/scripts/justmove_daily.py` 并设置执行权限。无参数运行只发送状态问询，不生成计划或训练记录；保留 `no_agent` 模式，让正常聊天中的 Agent 处理用户回复。

首次运行会把旧的 Skill 根目录 `user_profile.json` 迁移到 `~/.hermes/data/justmove/profile.json`，并隔离旧训练记录。若没有旧档案，先按数据契约询问用户并创建 `profile.json`，不要虚构档案字段。

## 表达与边界

- 强调少量完成优于完全放弃，不把周指南变成当天补量任务。
- 使用 session RPE 和 talk test；力量训练不鼓励力竭。
- 将普通酸痛与疼痛分开，不提供诊断。
- 解释科学依据时阅读 [references/evidence-model.md](references/evidence-model.md)；审核课程时读取 [references/sample-courses.json](references/sample-courses.json)。
- 仅服务 18–64 岁、以通用体能和基础力量为目标的健康成人。筛查未通过、警示症状或异常疼痛必须 `defer`。
