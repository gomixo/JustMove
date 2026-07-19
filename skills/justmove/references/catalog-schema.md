# 多来源课程目录契约

所有命令使用 UTF-8 JSON stdin/stdout。原始快照只读；目录脚本不生成缓存或索引文件。

## 命令

- `python scripts/course_catalog.py sources`：列出来源、内容类型、层级与过滤能力。stdin 传 `{}`。
- `python scripts/course_catalog.py overview`：传 `{"sources":["oppo_health","bilibili_cheese","local"]}`；省略时返回全部来源概要。
- `python scripts/course_catalog.py search`：按来源分组返回候选，默认每来源 6 条，最大 20 条。
- `python scripts/course_catalog.py get`：传 1–5 个完整引用，返回通用外壳与 `native` 原始记录。
- `python scripts/course_catalog.py children`：分页读取层级来源；不支持层级的来源明确报错。

## 稳定引用

```json
{"source":"oppo_health","snapshot_id":"<hash>","item_type":"session","item_id":"oppo-health:..."}
```

`session | lesson | routine` 可执行；`series` 只能作为父级，`reference` 只能检索和阅读，不能进入训练计划。

## 搜索

```json
{
  "sources": ["oppo_health", "local"],
  "query": ["肩颈", "放松"],
  "item_types": ["session", "routine"],
  "max_duration_minutes": 20,
  "limit_per_source": 6,
  "source_filters": {
    "oppo_health": {"category": ["保持健康"]},
    "local": {"modality": ["recovery"], "location": ["home"]}
  }
}
```

OPPO 过滤器：`category | difficulty | min_duration_minutes | max_duration_minutes`。
B 站课堂过滤器：`item_type | program_level | title_target_area | title_training_focus | min_duration_minutes | max_duration_minutes`。
本地过滤器：`modality | difficulty | location | equipment | min_duration_minutes | max_duration_minutes`。

结果在 `results_by_source` 中按来源分组；只比较同一来源内的排序。禁忌文本不参与正向匹配，推荐前必须对候选调用 `get`。

## 接入新来源

在 `scripts/catalog_sources/` 增加适配器，实现 `describe/overview/search/get`；层级来源再实现 `children`。保留来源的原始结构，仅把标题、内容类型、时长、难度、标签和父级等确实存在的概念映射到通用外壳，然后在 `course_catalog.py` 的注册表加入一行。

`bilibili_cheese` 的正式训练只根据标题提供 `program_level`、`title_target_areas` 和 `title_training_focus`。`review_status: title_only` 表示动作、分段、每课器械、实际强度和风险标签仍未知；课程级 `equipment_scope` 只表示不会超出该集合。
