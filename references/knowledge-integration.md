# 跨课件知识整合（Knowledge Integration）

## 1. 目标

同一门课的多份课件常常：

- 重复讲同一概念；
- 在不同课件分别给定义、公式、推导、例题；
- 使用不同表述/别名；
- 存在条件或符号冲突。

整合的目标是**一个概念一个规范条目，保留全部来源与差异**，而不是简单拼接。

## 2. 概念候选

从 extraction 中收集：

- `DEFINITION` / `THEOREM` / `FORMULA` / `DERIVATION` / `CONDITION` → 概念候选。
- `CORE`（subtype=method/property/classification/comparison）→ 概念候选。
- `EXAMPLE` → 挂到相关概念，不单独成为概念（除非是独立案例）。
- `INTRO` / `EXERCISE` / `OTHER` → 一般不建概念，挂到相关概念或待审核。

## 3. 同名判定

规范化键：

1. 去首尾空格、全半角统一（NFKC）。
2. 去标点/括号注释。
3. 去后缀：“的定义”“的概念”“（续）”“（1）”。
4. 英文统一小写。
5. 繁体转简体（如需要）。

规范化键相同 → 同名候选，仍要检查类型/上下文。

## 4. 异名同义判定

满足至少两条才合并：

| 证据 | 说明 |
|---|---|
| 定义语义等价 | 不是字面相似，而是所指对象/规则相同 |
| 公式相同/等价 | 变形、换符号但数学等价 |
| 章节上下文一致 | 同一节、同一知识链 |
| 明确别名 | 原文“又称/也叫/即/简称” |
| 前置/后续一致 | 依赖关系指向同一组概念 |

不满足 → 不合并。建 `related_to`（低置信）或 `pending_review`。

## 5. 合并字段

| 字段 | 规则 |
|---|---|
| `name` | 正式名称优先；别名进 `aliases` |
| `definition` | 最完整、最准确的一条；不拼接成病句 |
| `key_points` | 多来源补充取并集，去重；只放普适要点，例题/习题条目不得混入 |
| `formulas` | 全部保留；重复去重；不同形式标来源；例题的数值代入与计算结果不进 `formulas` |
| `conditions` | 并集；冲突进 `contradicts` |
| `examples` | 全部保留，标注来源页 |
| `exam` | explicit > inferred > none；保留所有 evidence |
| `review_blocks` | 待审核内容必须定位到段落块（target + reason + page）；无法定位时用 quote 兜底 |
| `sources` | 所有 file/page，不得只留一个 |
| `source_item_ids` | 所有映射到该概念的 item id |
| `confidence` | 取最低来源置信度；有冲突则 low |

## 6. 关系

| 关系 | 证据要求 | 反例 |
|---|---|---|
| `part_of` | “包括/属于/由…组成” | 仅同页出现 |
| `prerequisite_of` | “是…的基础/先修/需要先掌握” | 章节顺序相邻 |
| `derived_from` | “由…可得/推导/证明” | 公式形式相似 |
| `applied_in` | “用于/应用于/在…中使用” | 同章出现 |
| `related_to` | 无强证据但语义相关 | — |
| `contradicts` | 定义/公式/条件明确不一致 | 表述详略不同 |

每条关系必须有 `evidence`（原文短句 + file/page）和 `confidence`。

## 7. 矛盾处理

- 不擅自选“正确版本”。
- 两处来源都保留。
- 写 `contradictions[]`：`concept_id`、`field`、`source_a`、`source_b`、`description`、`needs_review`。
- 在 Obsidian 笔记与 `99_待审核` 中显示。

## 8. 覆盖账本

每个 extraction item 必须有去向：

- 合并进某概念 → `source_item_ids`
- 判为重复 → `unmerged_items` 说明“重复于 cXXX”
- 判为非知识 → `unmerged_items` 说明“INTRO/OTHER”
- 不确定 → `pending_review`

输出 `coverage` 统计：

```json
{"items_total": 500, "mapped": 420, "duplicates": 50, "non_knowledge": 25, "pending": 5}
```

`mapped + duplicates + non_knowledge + pending` 必须等于 `items_total`。

## 9. 跨课件补充的保留

- 同一概念在不同课件的不同讲法：进 `key_points`，标来源。
- 不同例题：全部保留。
- 不同公式形式：全部保留，标适用条件。
- 不要为了“笔记短”删掉条件或来源。

## 10. 质量自检

- 概念名是否重复/近义重复？
- 是否有“一个概念包住半章”的巨型条目？
- 关系是否都有证据？
- 冲突是否被静默合并？
- 是否所有 item 都有去向？

## 例题挂接（Example Linking）

例题笔记没有反向链接就会成为孤立笔记。挂接不能只靠标题字面匹配：中文标题常与概念名 paraphrase，相似度低于阈值。

推荐顺序：

1. **人工映射** `example_links_manual.json`：`{"例题标题": "知识点名"}`，用于语义相关但无字面重合的案例（如“学生学籍管理系统”→“线性表”）。
2. **页归属**：例题页属于哪个 deck concept，就挂哪个概念（extraction 的 `concepts[].sources` 已给出页范围）。
3. **概念来源页**：概念 `sources` 覆盖该页。
4. **标题相似度兜底**：仅在前三者失败时使用。

工具：

```bash
python <skill-dir>/scripts/link_examples.py \
  courses/<course-id>/work/synthesis.json --extractions courses/<course-id>/work/extracted \
  --manual courses/<course-id>/work/example_links_manual.json --write --strict
```

发布前 `validate_synthesis.py --strict-links` 必须通过；审计中 `no incoming wikilink (orphan)` 的例题数应为 0。

合并跨页例题时保留主题词：`例6-2：示例主题` 不能截成 `例6-2`。
