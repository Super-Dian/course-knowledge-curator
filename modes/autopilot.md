# AUTOPILOT — 从原始课件到交付笔记

## 何时使用

用户说“我把课件放进去了”“把这门课整理成 Obsidian”“自动跑完”，或一次性给出一门课的多份 PPTX/PDF。

目标：**确定性步骤全部交给 `scripts/course.py`，Agent 只负责 EXTRACT 和 SYNTHESIZE。**

## 0. 先确认工作区

```bash
cd <workspace>
python <skill-dir>/scripts/course.py doctor --json
```

`doctor` 必须返回 `ok: true`。检查 Python 版本、核心 Python 包、Docling、pdftoppm、至少一个渲染引擎、知识库可写性，并返回 `workspace` 状态；失败时按输出 `hints` 引导用户手动安装（不静默继续）。

- 若 `workspace.initialized` 为 `false` 或 `hints` 提示工作区未初始化：先向用户确认目标仓库根目录，再显式传 `--workspace <repo-root>` 执行 `init`；不要把陌生当前目录直接当作工作区。
- 若目录非空且未初始化：先提醒用户可能新增/重写索引，确认并备份后再初始化。
- `--force`、`--write`、`--apply`、`--publish` 等写操作前必须先向用户说明并取得确认。

## 1. 新建课程（仅第一次）

```bash
python <skill-dir>/scripts/course.py init \
  --id demo-course \
  --name 示例课程 \
  --source "<课件目录>" \
  --term 2026-fall \
  --json
```

`init` 会：

- 建 `courses/<id>/work/{parsed,pages,extract_input,extracted,slide_images,reports,history}`；
- 为中文文件名生成稳定 slug（`ch01`、`ch02`…），写入 `slug-map.json`；
- 写 `course.yaml`，并登记到 `registry.yaml`；
- 生成/更新 `课程知识库/00_总览/全部课程.md`。

已有课程跳过这一步。

## 2. INGEST

```bash
python <skill-dir>/scripts/course.py ingest \
  --course data-structures --json
```

- 按 sha256 跳过未变化文件；只解析新增/变更文件。
- 变更文件会先把旧 `pages/<slug>` 归档到 `work/history/`。
- 失败文件写入 `failed`，不静默跳过。
- 扫描 PDF 加 `--ocr`。

若 `failed` 非空，停止，先解决解析失败；不要带着缺页继续。

## 3. 页图

```bash
python <skill-dir>/scripts/course.py slides \
  --course data-structures --engine auto --json
```

- PPTX：PowerPoint → PDF → JPEG；失败回退 officecli。
- PDF：`pdftoppm`。
- 已有图片默认跳过；需要重渲染加 `--force`。

## 4. 检查下一步

```bash
python <skill-dir>/scripts/course.py check \
  --course data-structures --json
```

看三个字段：

- `missing_parse`：必须为空；
- `missing_extract`：接下来要逐份提取的 slug；
- `next`：可直接执行的下一步提示。

## 5. EXTRACT（Agent）

对 `missing_extract` 中的每一份：

1. 读取 `courses/<id>/work/extract_input/<slug>.md`；
2. 按 `references/extraction-schema.json` 和 `references/knowledge-taxonomy.md` 提取；
3. 写到 `courses/<id>/work/extracted/<slug>.json`；
4. 校验：

```bash
python <skill-dir>/scripts/validate_extraction.py \
  courses/<id>/work/extracted/<slug>.json \
  --source-name "<原始文件名>"
```

校验失败必须修到通过；不得跳过页面、伪造页码或把 inferred 写成 explicit。

## 6. SYNTHESIZE（Agent）

```bash
python <skill-dir>/scripts/prepare_synthesis_input.py \
  --extractions courses/<id>/work/extracted \
  --out courses/<id>/work/synthesis-input.json
```

Agent 生成 `courses/<id>/work/synthesis.json`，然后：

```bash
python <skill-dir>/scripts/validate_synthesis.py \
  courses/<id>/work/synthesis.json \
  --extractions courses/<id>/work/extracted
```

再跑一次 `course.py check`，应看到 `next` 指向 publish。

## 7. 草稿

```bash
python <skill-dir>/scripts/course.py publish \
  --course data-structures --draft --json
```

检查目标课程目录下的 `99_待审核/drafts/`：

- 概念笔记有 `## 原始来源` 和页码；
- 公式/图片页有 `needs_review`；
- 冲突为空，或冲突已人工处理。

## 8. 正式发布

```bash
python <skill-dir>/scripts/course.py publish \
  --course data-structures --publish --max-images 2 --json
```

`--publish` 会：

- 写正式笔记，保留 `## 人工补充`，按哈希保护人工修改；
- MOC 中给出 Obsidian 原生关系图过滤说明（`tag:#course/<slug>`）；
- 更新 `course.yaml`、`registry.yaml`、`全部课程.md`；
- 统计笔记数。

## 9. 审计

```bash
python <skill-dir>/scripts/course.py audit --json
```

必须 `ok: true`，且 `errors`、`duplicate_basenames` 为空。`warnings` 逐条判断；不能确认的写入 `99_待审核`，不要静默忽略。

## 10. 汇报

给用户至少报告：

- 课程、课件数、总页数、已提取页数；
- 概念/例题/关系数（从 `synthesis.json`）；
- 笔记数、页图数；
- `needs_review` 数量；
- 解析失败、提取校验失败、发布冲突、审计错误；
- 下一步（补提取/补图/人工确认）。

## 停止条件

遇到以下情况立即停止并报告，不要继续发布：

- `doctor` 失败；
- `ingest` 有 `failed`；
- `manifest.json` 页数与原始课件不一致；
- `validate_extraction.py` 或 `validate_synthesis.py` 失败；
- `publish` 出现冲突且未处理；
- `audit` 有 errors 或重名；
- 用户没有确认写入真实 Vault。

## 禁止

- 不用模型输出覆盖原始解析；
- 不把跨课程同名概念自动合并；
- 不在未审计时同步到真实 Vault；
- 不伪造页码、考点、公式或关系。
