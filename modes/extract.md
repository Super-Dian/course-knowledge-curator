# EXTRACT — 逐页结构化知识提取

## 目标

对**每一页**做分类与知识项提取，输出符合 `references/extraction-schema.json` 的 JSON。禁止“读完整份课件后写摘要”。

## 输入

- `courses/<course-id>/work/extract_input/<slug>.md`（由 `build_extract_input.py` 生成）
- `references/knowledge-taxonomy.md`
- `references/extraction-schema.json`

## 执行方式

- 单份课件：直接按页读取，逐页输出。
- 多份课件：每份独立处理，不要在一个上下文里混合多份课件的页面；最后再统一校验。
- 页数很多（>100）时，可分段落读取，但必须保证 `pages` 覆盖 1..N，不能只提取前半部分。

## 每页必须产出

```json
{
  "page_number": 12,
  "page_type": "DEFINITION",
  "title": "逻辑函数的表示方法",
  "content": ["原文行 1", "原文行 2"],
  "knowledge_items": [],
  "formulas": [],
  "source_assets": [],
  "extraction_confidence": "high",
  "unresolved_issues": [],
  "processing_status": "processed"
}
```

- `content`：忠实阅读顺序文本；可去掉页脚页码/重复页眉，不得改写。
- `knowledge_items`：按 taxonomy 拆分；一个定义/一条定律一个 item，不要把整页塞进一个 item。
- `formulas`：来自 `[公式]` 行的 LaTeX；标记 `source: omml`；文本公式用 `docling_text`。
- `source_assets`：图片/表格所在页与说明；不要描述图片里看不见的内容。
- `extraction_confidence`：high/medium/low。
- `unresolved_issues`：图片公式、OCR 噪声、缺页、语义不明等。

## 知识点字段

每个 item 至少包含：

- `id`：`<slug>-p<三位页码>-k<两位序号>`，全局唯一。
- `name`、`type`、`subtype`（可选）。
- `statement`：1–3 句忠实陈述。
- `details`：分点细节。
- `formulas`：相关公式。
- `conditions`：适用条件。
- `example`：仅 EXAMPLE 使用（problem/steps/answer）。
- `source`：file/page/quote（quote 必须是本页原文）。
- `exam`：explicit/inferred/evidence，严格按 taxonomy。
- `prerequisites` / `related`：可留空，关系不要凭空造。
- `confidence`、`needs_review`、`review_reason`。

## EXAM 规则（再次强调）

- 只有“考点/考试重点/必考/重点掌握/考试要求/本章重点/本节重点”才是 explicit。
- “掌握/理解/熟悉/注意/小结”是 inferred。
- `evidence` 必须引用原句 + 页码；否则不标。
- 宁可漏标，不可把模型判断写成教师明确考点。

## 公式规则

- PPTX 的 `[公式]` 来自 OMML 转换；逐条判断是否属于当前知识点。
- 明显异常（空、括号不配对、乱码、上下标错位）→ `needs_review: true`，写原因。
- 页面明显有公式但 `[公式]` 为空 → 说明是图片公式，标 `needs_review`，不要手写“看起来应该是什么”。
- 公式的 `plain` 可填幻灯片上的文字形式，便于对照。

## 图片/表格规则

- `[图片 bbox=...]` 只表示位置；不得猜测图片内容。
- 表格文本可用，但合并单元格/跨行可能失真；复杂表格标 `needs_review`。
- 电路图、波形图、状态图：可在 `source_assets.description` 写“电路图/波形图/状态图”，不写具体连接关系，除非文字明确说明。

## 输出与校验

写到 `courses/<course-id>/work/extracted/<slug>.json`，然后：

```bash
python <skill-dir>/scripts/validate_extraction.py \
  courses/<course-id>/work/extracted/<slug>.json --source-name "<原始文件名>"
```

必须 PASS：页数完整、ID 唯一、source.page 与页一致、explicit 有明确措辞、needs_review 有原因。

## 质量自检

- 每页都有记录；空白页也有 `page_type`。
- 定义/定理/公式/例题没有被合并成“大杂烩”。
- 例题与正式知识分开。
- 图片页没有被当成“已理解”。
- 没有编造页码、来源、条件。
