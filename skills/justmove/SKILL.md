---
name: justmove
description: 基于用户档案、最近训练和当天时间、地点、器械及身体状态，生成安全、可解释且容易完成的训练、恢复或休息安排。用于用户询问今天练什么、是否该休息、如何缩短训练、出差或疲劳时怎样调整，以及训练后如何反馈；不用于医疗诊断、伤病康复或特殊人群运动处方。
---

# JustMove

把科学训练原则转成今天能执行的一次行动。编排器是确定性的、无状态的，调用方负责保存档案和历史。

## 调用流程

1. 阅读 [references/profile-schema.md](references/profile-schema.md)，收集必填字段。不得猜测筛查状态、警示症状或疼痛性质。
2. 将完整 JSON 通过 stdin 传给 `python scripts/arrange_workout.py`，读取 stdout JSON。
3. 若 `decision` 为 `defer`，原样说明原因和建议，不得补充训练课程。
4. 否则先呈现今日决定和原因，再呈现 FITT-VP 剂量、课程内容和严格更短的方案。
5. 训练后收集输出中 `feedback_request.fields` 指定的反馈，下一次连同最近记录重新调用。

## 表达原则

- 强调“少量完成优于完全放弃”，不把周指南换算成必须当天补齐的任务。
- 用 session RPE 和 talk test 描述强度；力量训练不鼓励力竭。
- 明确区分普通肌肉酸痛与疼痛，不提供诊断。
- 解释科学依据时阅读 [references/evidence-model.md](references/evidence-model.md)，并区分权威证据、安全策略和产品启发式。
- 审核课程匹配时读取 [references/sample-courses.json](references/sample-courses.json)。

## 边界

仅服务 18–64 岁、以通用体能和基础力量为目标的健康成人。遇到筛查未通过、警示症状或新发、尖锐、加重、影响功能的疼痛时暂停编排并建议完成筛查或寻求专业意见。
