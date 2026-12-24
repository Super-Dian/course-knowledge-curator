# INGEST — 导入并解析一批课件

> 优先用 `course.py ingest --course <id>`；本节是底层解析细节。

## 目标

把原始 PPTX/PDF 变成**逐页事实层**：`pages.jsonl` / `pages_enriched.jsonl` / `manifest.json`，不在这里做知识总结。

## 前置检查

1. 确认输入路径与文件清单；原始文件只读，不复制、不改名、不覆盖。
2. 确认 Docling 可用：

   ```bash
   docling --version
   ```

3. 如果用户没有独立环境，按 `references/docling-workflow.md` 创建 `.venv`；不要污染系统 Python。
4. 确认不会把课件上传到云端。Docling 首次解析 PDF 会从 Hugging Face 下载模型权重，但课件内容不出本机。

## 执行

```bash
python <skill-dir>/scripts/batch_parse.py \
  --input "<课件目录或文件...>" \
  --out courses/<course-id>/work \
  --course "<课程名>" \
  [--slug-map slug-map.json] \
  [--ocr]          # 仅扫描型 PDF
```

- PPTX 走原生解析，秒级；PDF 首次会下载模型。
- 扫描 PDF 必须加 `--ocr`（RapidOCR 全页 OCR）。
- `--slug-map` 用于给中文文件名指定稳定 ASCII slug，例如：

  ```json
  {"第1章-示例课件.pptx": "ch01", "第2章-示例课件.pptx": "ch02"}
  ```

## 必查项

逐份检查 `manifest.json`：

| 检查 | 通过标准 | 不通过时 |
|---|---|---|
| `page_count` | 等于 PPTX slide 数 / PDF 物理页数 | 记录 `page_count_mismatch`，不得继续当作完整 |
| `parsed_page_count` | 等于 `page_count` | 找出缺失页，重跑或标记 |
| `empty_pages` | 允许存在，但必须列明 | 在提取时标 `BLANK`/`TRANSITION`，不能静默跳过 |
| `formulas` | PPTX 应等于 OMML 计数 | 差异记录，检查图片公式 |
| `pictures` | 与 JSON `pictures` 对比 | 缺负载的图片记录页码 |
| `elapsed_seconds` | 记录 | 异常慢时检查模型/文件 |

另查：

- `courses/<course-id>/work/pages/<slug>/omml_report.json`：公式页数、公式数。
- `courses/<course-id>/work/parsed/<slug>/`：md + json 都在；图片是否导出。
- 演讲者备注：如果 PPTX 有实质备注，Docling 默认 Markdown 不导出，需要从 JSON `NOTES` 层或 notesSlide XML 补；备注为空时可在记录中注明，但流程必须检查。

## 页面完整性

- 对每一页生成一条记录，哪怕是空白页。
- 页码从 1 开始，连续，不重排。
- 不得把“目录页”“过渡页”“纯图页”过滤掉。

## 输出

```text
courses/<course-id>/work/
├── batch-manifest.json
├── parsed/<slug>/<stem>.md
├── parsed/<slug>/<stem>.json
├── pages/<slug>/pages.jsonl
├── pages/<slug>/pages_enriched.jsonl
├── pages/<slug>/omml_report.json      # PPTX
├── pages/<slug>/manifest.json
└── extract_input/<slug>.md
```

## 失败处理

- 某个文件失败：记录到 `batch-manifest.json`，继续处理其余文件。
- 页数不一致：先查 PPTX 是否有隐藏页/节；不要用“转换后页数”强行对齐。
- 公式/图片异常：写入 `manifest.json` 与后续 `unresolved_issues`，不要猜。
- 不因单个文件失败停止整批；但最终报告必须列出所有失败。
