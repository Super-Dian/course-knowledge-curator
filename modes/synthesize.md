# SYNTHESIZE — 跨页、跨课件整合

## 目标

把多份 `courses/<course-id>/work/extracted/<slug>.json` 合并成一份**可发布的概念体系**：同一概念只保留一个规范条目，保留所有来源的补充信息，建立有证据的关系，标出矛盾与待审核项。

这是与“普通课件摘要”的分水岭。

## 输入

- 所有 extraction JSON
- `references/knowledge-integration.md`
- `references/knowledge-taxonomy.md`

先运行：

```bash
<project>/python <skill-dir>/scripts/prepare_synthesis_input.py \
  --extractions courses/<course-id>/work/extracted --out courses/<course-id>/work/synthesis-input.json
```

得到紧凑的 deck concepts + items + formulas + example 字段，避免把全部原始 JSON 塞进上下文。

## 步骤

### 1. 收集候选概念

按 `knowledge_items[].type` 过滤出可成为独立笔记的条目：`CORE / DEFINITION / THEOREM / FORMULA / DERIVATION / CONDITION / EXAMPLE`。`INTRO / EXERCISE / OTHER` 一般不单独建概念，但可挂到相关概念或例题。

### 2. 同名识别

- 规范化：去空格、全半角统一、去掉“的定义/的概念”等后缀、繁体转简体（如需要）。
- 同名 + 同类型/相近类型 → 候选合并。

### 3. 异名同义识别

只有满足下列**至少两条**才合并：

- 定义语义等价（不是字面相似）。
- 公式相同或等价。
- 前置/后续关系一致。
- 同一课件章节上下文一致。
- 别名在原文中明确出现（“又称”“也叫”“即”）。

不确定时**不合并**，放入 `pending_review`，并在两个概念间加 `related_to`（低置信度）。

### 4. 合并规则

- 规范名：优先教师/教材使用的正式名称；别名放 `aliases`。
- 定义：保留最完整的一条；不同来源的补充放入 `key_points`。
- `key_points` 只放普适要点；课件例题/习题（含“例1.1：…”“习题1：…”等）一律进 `examples[]`，禁止写入 `key_points`。
- `formulas` 只放通用公式；例题中的数值代入、计算结果（如 `=FUNC(1,2,3)`）不放 `formulas`。
- 公式：全部保留；重复公式去重；不同形式标注来源。
- 条件：取并集；若条件冲突 → `contradicts`。
- 例题：全部保留，挂到概念下。
- 考点：explicit 优先于 inferred；两者都记录证据。
- 待审核：`needs_review: true` 的概念必须为每一条不确定内容写入 `review_blocks[]`：`id`、`target`（如 `definition`、`key_points[2]`、`formulas[1]`、`knowledge_supplement.notes[0]`）、`reason`、`page`/`pages`、`severity`；无法定位时用 `quote` 保留原文片段。`review_reasons` 保留为摘要。
- 来源：保留所有 `file/page`，不得只留一个。

### 4.1 例题挂接（必须）

每道 `EXAMPLE` 都要进入 `examples[]` 并带 `related_concept_ids`，至少挂接到一个知识点。

优先级：

1. **人工映射**：`courses/<course-id>/work/example_links_manual.json`，格式 `{"例题标题": "知识点名"}`。
2. **页归属**：例题所在页被 extraction 的 deck concept 覆盖 → 挂到该概念；多个命中时按标题相似度取最高。
3. **概念来源页**：概念 `sources` 覆盖该页。
4. **标题相似度兜底**：阈值 0.45，只做保底，不要作为主依据。

```bash
python <skill-dir>/scripts/link_examples.py   courses/<course-id>/work/synthesis.json   --extractions courses/<course-id>/work/extracted   --manual courses/<course-id>/work/example_links_manual.json --write --strict
```

合并跨页例题时，标题必须保留主题词；不要把 `例6-2：示例主题` 截成 `例6-2`。

### 5. 关系

只允许：`part_of`、`prerequisite_of`、`derived_from`、`related_to`、`contradicts`、`applied_in`。

- `part_of` / `prerequisite_of` / `derived_from` / `applied_in` 必须有文字证据（“是…的基础”“用于…”“由…可得”“包括”）。
- 仅同页/同章出现 → 最多 `related_to`，或省略。
- 每条关系带 `evidence`（原文短句 + 来源）与 `confidence`。
- 跨章节关系单独标记，供 Obsidian 关系图/局部图谱使用。

### 6. 矛盾检测

- 同一公式的条件/符号/结论不一致。
- 同一术语定义不一致。
- 不同课件的数值/分类冲突。
- 处理：不擅自裁决；写入 `contradictions[]`，两处来源都保留，标 `needs_review`。

### 7. 覆盖检查

每个 extraction 的每个知识 item 必须：

- 映射到某个 concept 的 `source_item_ids`，或
- 明确列入 `unmerged_items`（附原因：重复/非知识/低置信/待审核）。

不允许“默默丢掉”。

## 输出：`courses/<course-id>/work/synthesis.json`

```json
{
  "course": "示例课程",
  "course_slug": "example-course",
  "docling_version": "2.156.0",
  "chapters": [
    {
      "name": "第1章 示例章节",
      "deck_chapters": ["第1章 示例章节"],
      "concept_ids": ["c001", "c002"]
    }
  ],
  "concepts": [
    {
      "id": "c001",
      "name": "示例概念",
      "aliases": ["示例别名"],
      "type": "DEFINITION",
      "definition": "……",
      "key_points": ["……"],
      "formulas": [{"latex": "y=f(x)", "plain": "y=f(x)", "role": "definition", "source": "docling_text", "condition": ""}],
      "conditions": ["……"],
      "derivation": "",
      "properties": ["……"],
      "examples": [
        {"title": "例1.1 示例例题", "problem": "……", "steps": ["……"], "answer": "……", "sources": [{"file": "第1章-示例课件.pptx", "page": 11}]}
      ],
      "exam": {"status": "explicit|inferred|none", "evidence": ["第29页：……"], "pitfalls": ["……"]},
      "prerequisites": ["前置概念"],
      "followups": ["后续概念"],
      "related": ["相关概念A", "相关概念B"],
      "sources": [{"file": "第1章-示例课件.pptx", "page": 9}],
      "source_item_ids": ["ch02-p009-k01"],
      "confidence": "high",
      "needs_review": false,
      "review_reasons": []
    }
  ],
  "relations": [
    {"from": "c001", "to": "c002", "type": "prerequisite_of", "evidence": ["第2页：示例概念是后续概念的基础"], "confidence": "high", "needs_review": false}
  ],
  "examples": [
    {"id": "E01", "title": "例1.1 示例例题", "problem": "……", "steps": ["……"], "answer": "……", "sources": [{"file": "第1章-示例课件.pptx", "page": 11}], "related_concept_ids": ["c001"], "source_item_ids": ["ch01-p011-k01"]}
  ],
  "contradictions": [],
  "unmerged_items": [],
  "pending_review": [],
  "failures": [],
  "summary": {"one_line": "", "core_topics": [], "exam_highlights": [], "open_questions": []}
}
```

## 质量门槛

- 概念数明显少于 item 数：正常，但每个 item 必须有去向。
- 不允许仅因名称相似就合并；合并必须有证据。
- 不确定的合并/关系必须 `needs_review`。
- 输出后运行 `validate_synthesis.py`，确认覆盖账本闭合。
- 再运行 PUBLISH 的草稿生成，抽样检查 10 个概念。
