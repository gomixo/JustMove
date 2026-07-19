# JustMove

## 项目简介

JustMove 是一个可接入个人 Agent 的健身编排 Skill。它不试图再提供一堆课程，而是回答一个更实际的问题：结合你的长期情况和今天的现实条件，怎样最容易、合理地动起来。

## 目标

项目根据长期目标、身体限制、近期训练，以及当天的时间、地点、器械和状态，生成训练、恢复或休息安排。它希望人在出差、疲劳、时间不足等变化中仍能维持可持续训练，并利用完成度、主观强度和疼痛反馈逐渐形成个性化节奏。

## 理念

只要开始，就已经赢了。训练计划应服务于生活，而不是反过来要求生活迁就计划。科学原则负责安全边界和训练剂量，现实条件决定今天如何执行；少量完成，通常优于因计划不合适而完全放弃。

## 实现方式

JustMove 用 FITT-VP 管理周训练方向，以 WHO、ACSM 和 PAR-Q+ 作为活动量、力量训练与安全筛查的依据，再通过统一课程目录从 OPPO 和项目内置课程中匹配当天可执行的内容。各来源保留自己的原始结构，通过轻量适配器接入同一套查询命令。Hermes adapter 将方案先保存为 pending，只有用户确认后才把实际课程、完成度、session RPE 和疼痛变化写入历史。

## 项目边界

V0 只面向 18–64 岁、已通过活动准备筛查的健康成人，目标是通用体能、基础力量和持续完成率。它不提供医疗诊断、伤病康复或特殊人群运动处方；当前接入的是只读 OPPO 课程快照和项目内置课程，尚未接入健康设备或实时课程 API。`demo/` 仅展示交互，所有编排规则以 Skill 为准。

## 课程数据

- `oppo-health-courses.json`：OPPO 健康应用课程快照，包含 518 门课程的标题、时长、分类、难度和可用的课程详情。推荐前仍需检查适用人群、禁忌、练前准备和身体反应。
- `bilibili-cheese-courses.json`：哔哩哔哩课堂《男性腹肌打造瘦肚子》课程目录快照，包含 1 个系列和 97 个课节。训练课仅基于标题标注等级、目标区域和训练侧重；动作、分段、每课器械、实际强度和风险信息未知，不能据此推断。

两份快照均为只读目录数据，通过 `course_catalog.py` 查询；课程可用性、来源条款和实时内容以原始平台为准。

## 当前结构

- `skills/justmove/`：核心 Skill、确定性剂量编排器、统一课程目录、来源适配器、Hermes adapter 和数据契约。
- `demo/`：冻结的界面演示，内部计划数据只是 mock。
- `docs/`：项目设计与研究笔记的本地 junction。

运行 `python skills/justmove/scripts/course_catalog.py --self-test`、`python skills/justmove/scripts/arrange_workout.py --self-test` 和 `python skills/justmove/scripts/hermes_adapter.py --self-test` 可验证目录、核心场景与反馈闭环。详细依据见[证据模型](skills/justmove/references/evidence-model.md)，输入输出见[数据契约](skills/justmove/references/profile-schema.md)，目录接口见[课程目录契约](skills/justmove/references/catalog-schema.md)。
