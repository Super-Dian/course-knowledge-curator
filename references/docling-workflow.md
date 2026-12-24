# Docling 工作流约定

> 通用 Docling 用法见已安装的 `docling` Skill；本文件记录本流程的约定与命令。

## 1. 环境

```bash
uv venv --python 3.12 .venv
# macOS/Linux: .venv/bin/python；Windows: .venv\Scripts\python.exe
uv pip install --python .venv/bin/python docling onnxruntime pypdf reportlab pillow jsonschema pystache
```

- 使用 Python 3.10–3.12 的独立环境；不要直接用系统较新版本 Python 安装。
- 可选：若使用 Claude Code，可安装官方 Docling Skill：`uvx library-skills --claude -y --skill docling`；本 Skill 通过 Docling CLI 调用，不依赖该 Skill。

## 2. PPTX 解析

```bash
docling convert "<deck.pptx>" \
  --to md --to json \
  --image-export-mode referenced \
  --output courses/<course-id>/work/parsed/<slug>/
```

- PPTX 是原生解析，不走 OCR；PDF 首次解析可能下载模型权重。
- `--image-export-mode referenced` 避免 Markdown 里塞 base64。
- 必须同时保留 md 与 json：md 供人读，json 供结构化与溯源。

## 3. 逐页分组

```bash
python <skill-dir>/scripts/docling_pages.py \
  courses/<course-id>/work/parsed/<slug>/<stem>.json courses/<course-id>/work/pages/<slug> --source-name "<原始文件名>"
```

- 按 `body.children` 的 `slide-N` 顺序遍历，按 `prov.page_no` 分桶。
- 输出 `pages.jsonl`、`manifest.json`、`pictures/`。
- 每页记录：页码、标题、文本块（kind/text/bbox）、图片数、表格数、字符数、空页标记。

## 4. 公式补丁（PPTX 必需）

```bash
python <skill-dir>/scripts/omml_latex.py \
  "<deck.pptx>" courses/<course-id>/work/pages/<slug>/pages.jsonl courses/<course-id>/work/pages/<slug>/pages_enriched.jsonl \
  --report courses/<course-id>/work/pages/<slug>/omml_report.json
```

原因：Docling 2.156.0 解析 PPTX 时只保留 OMML 公式内文字，丢失上下标/上划线/分式结构。

支持的 OMML 元素：

- `sSub` / `sSup` / `sSubSup`
- `f` / `rad`
- `acc` / `bar`
- `d`（括号/定界符）
- `nary`（求和/积分）
- `func` / `limLow` / `limUpp`
- `m`（矩阵）/ `eqArr` / `groupChr`

限制：

- 只处理公式对象；图片公式无法还原。
- 复杂嵌套可能产生排版噪声，需抽查。
- 公式是否正确以原始幻灯片渲染图为准。

## 5. PDF

### 文字层 PDF

```bash
docling convert "<doc.pdf>" --to md --to json \
  --image-export-mode referenced --output courses/<course-id>/work/parsed_pdf/<slug>/
```

### 扫描 PDF

```bash
docling convert "<scan.pdf>" --to md --to json \
  --image-export-mode referenced \
  --ocr --ocr-mode full_page --ocr-engine rapidocr \
  --output courses/<course-id>/work/parsed_pdf/<slug>/
```

- RapidOCR 需要 `onnxruntime`。
- 扫描页必须保留原图；OCR 阅读顺序可能错位。
- 图片型 PDF 的 OCR 文本可能挂在 PictureItem 下；CLI Markdown 可能漏，JSON 仍在。

## 6. 页码对应

| 类型 | 规则 | 说明 |
|---|---|---|
| PPTX | `page_no = slide_index + 1` | 以 manifest/解析结果校验 |
| PDF | 物理页号 | 与源 PDF 页数一致 |
| 转换后 PDF | **不能**反推原始幻灯片号 | — |
| 自定义印刷页码 | 需人工核对 | 需结合原始页面 |

## 7. 演讲者备注

- Docling 将备注放在 `NOTES` 层；默认 Markdown 只导出 `BODY`。
- 处理方式：查 JSON `texts[].content_layer == "notes"`；若为空，检查 `ppt/notesSlides/notesSlideN.xml`。
- 备注可能为空，也可能含实质内容；流程必须检查，不能假设“没有备注”。

## 8. 图片/表格

- picture 的 `image.uri` 可能是 `data:image/...;base64`；`docling_pages.py` 会导出 PNG。
- 少数 picture 可能没有 `image` 负载；记录页码，人工看渲染图。
- PPTX 内图片文字不 OCR；图片中的公式/标注必须人工确认。
- 表格：真值表通常可识别；用形状绘制的表可能为 0 个 table。

## 9. 失败处理

- 页数不一致：先查隐藏页/节，不得用转换页数强行对齐。
- 空页/低文本页：保留记录，标 `BLANK`/`TRANSITION`/`MIXED`。
- 公式/图片异常：`needs_review: true` + 原因 + 页码。
- 单文件失败：记录到 manifest 并返回非零；上层据此停止或重试。
