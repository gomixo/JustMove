# 证据模型

JustMove 把规则分成三层。输出中的 `evidence` 和 `heuristics_applied` 分别说明依据与调整，不把产品阈值包装成医学结论。

## 权威依据

| 标签 | 在 V0 中的用途 | 来源 |
| --- | --- | --- |
| `WHO_2020_ADULT_ACTIVITY` | 18–64 岁成人长期方向：每周 150–300 分钟中等强度等价有氧活动，并至少 2 天进行主要肌群力量活动；任何活动都比没有好 | [WHO Guidelines on Physical Activity and Sedentary Behaviour](https://www.who.int/publications/i/item/9789240015128) |
| `ACSM_FITTVP` | 用频率、强度、时间、类型、总量和进阶描述训练剂量 | [ACSM Exercise Testing and Prescription](https://www.acsm.org/docs/default-source/publications-files/acsms-exercise-testing-prescription.pdf) |
| `ACSM_2026_RESISTANCE` | 一致性优先；主要肌群每周至少两次；基础力量训练可按每动作约 2 组编排，不要求力竭 | [ACSM 2026 Resistance Training Position Stand infographic](https://www.acsm.org/wp-content/uploads/2026/03/Resistance-Training-Position-Stand-infographic.pdf) |
| `PARQ_PLUS_2025` | 活动准备筛查和需要进一步专业评估的边界 | [PAR-Q+ 2025 Quick Guide](https://eparmedx.com/wp-content/uploads/2025/04/2025PARQPlusQuickGuide.pdf) |

## 保守安全策略

- V0 不安排高强度训练；筛查状态未知时只允许恢复或轻强度活动。
- 新发、尖锐、加重或影响功能的疼痛，以及警示症状，直接输出 `defer`。
- 普通延迟性肌肉酸痛可通过降量或避开相关肌群处理，但不据此诊断伤病。
- 训练要求均保留严格更短、器械要求不增加的版本。

这些是 V0 的风险控制边界，不代表对个体作出的医疗判断。

## 待校准的产品启发式

- 不活跃用户先在当前滚动七天基线上增加一个可完成课程，不强迫立刻达到完整周目标。
- 完成比例低于 75%、RPE 超出目标或疼痛加重时，下一次下降一个剂量档。
- 连续两次完成比例至少 90%、RPE 合理且无疼痛时，只提升一个 FITT-VP 维度。
- 避免连续两天训练相同主要肌群；错过训练不补偿性堆量。
- 安全和时长相同时，优先使用用户已有器械；这只是课程匹配偏好，不代表器械训练天然更优。
- 未收到反馈表示结果未知，不能推断为完成或未完成。

75%、90% 和连续次数都是产品起始值，必须用真实完成率、RPE 与疼痛反馈继续校准。

## 结构参考

[wger](https://github.com/wger-project/wger) 用于理解动作、器械、肌群和记录模型；[Liftosaur](https://www.liftosaur.com/docs/docs.html) 用于理解完成结果驱动的进阶状态；[free-exercise-db](https://github.com/yuhonas/free-exercise-db) 是后续动作数据候选。V0 不复制这些项目的代码或数据。
