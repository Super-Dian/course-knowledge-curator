---
name: course-knowledge-curator
description: >
  将大学课程课件（PPTX、PDF、DOCX）解析为可回溯的结构化知识，逐页提取核心概念、定义、定理、公式、适用条件、推导、教师明确考点、例题与背景材料，完成跨课件去重与知识体系整合，写入 Obsidian 并利用 Obsidian 原生关系图与链接组织知识图谱。适用于“把这门课的课件整理成 Obsidian 知识库”“跨课件合并知识点”“找出考点和例题”“给课程建知识图谱”“增量更新新课件”“审核已有课程笔记”等请求。触发词包括：课件整理、课程知识库、PPT 转笔记、跨课件整合、考点提取、知识图谱、Obsidian 课程笔记、Docling 解析、增量更新。
license: MIT
compatibility: Requires Docling >=2.156,<3 and Python >=3.10,<3.13. Obsidian desktop optional for link audits and graph view. Uses the installed docling and obsidian skills when available.
metadata:
  version: "1.0"
  upstream-docling: https://docling-project.github.io/docling/
allowed-tools: Bash(docling:*) Bash(python3:*) Bash(python:*) Read Write Edit Glob Grep
---

# Course Knowledge Curator

把“分散课件”变成“可验证的课程知识体系”。本 Skill 负责**知识层**：分类、提取、跨课件整合、写入 Obsidian、构建知识关联、审计。文档解析交给已安装的 `docling` Skill；Obsidian 语法交给 `obsidian-markdown`；知识图谱直接使用 Obsidian 原生关系图与双向链接，不生成外部静态图文件。

## 资源位置（智能体必读）

本 Skill 的资源均位于包含本 `SKILL.md` 的目录（下称 `<skill-dir>`）；不要把 `<skill-dir>` 假设为当前工作目录：

- `modes/`：任务模式说明（`autopilot` / `extract` / `synthesize` / `publish` / `audit` / `update` / `ingest`）。
- `references/`：`extraction-schema.json`、分类体系、写作/整合/质量规范。
- `scripts/`：确定性管线脚本；统一通过当前 Python 解释器执行，例如 `python <skill-dir>/scripts/course.py ...`。
- `templates/`：Obsidian 笔记与索引模板。
- `tests/`：自动化回归测试与手工检查清单。

工作区由最近的 `registry.yaml` 或 `--workspace` / `COURSE_WORKSPACE` 确定；中间产物在 `courses/<course-id>/work/`；交付知识库默认在 `课程知识库/<课程名>/`（可在 `registry.yaml` 的 `knowledge_base` 改写）。执行任何流程前先运行 `python <skill-dir>/scripts/course.py doctor --json`；缺失依赖时按 `hints` 向用户说明手动安装步骤，不得静默继续。

## 何时使用

- 用户给出一门课的一批 PPTX/PDF，要求整理成 Obsidian 笔记或知识库。
- 用户要求跨多份课件合并同一知识点、去重、建立前后置关系。
- 用户要求区分“教师明确考点”和“一般重点”，或整理例题/习题。
- 用户要求为课程建立知识图谱/知识关联（用 Obsidian 原生关系图）。
- 用户要求对新课件做增量更新，或审核已有课程笔记的遗漏/断链/公式问题。

## 不做什么

- 不做整份课件的“摘要”。必须逐页分析，再跨页/跨课件归纳。
- 不把 Docling Markdown 直接当笔记。原始解析与生成内容必须分离。
- 不伪造页码、来源、考点或知识关系。
- 不覆盖用户已有的人工笔记；不把原始课件上传到云端。
- 不承诺未经验证的准确率。

## 模式路由

| 用户意图 | 模式 | 读取 |
|---|---|---|
| 给课件并要求一路跑到笔记 | `AUTOPILOT` | `modes/autopilot.md` |
| 导入一批课件、解析、检查页数 | `INGEST` | `modes/ingest.md`, `references/docling-workflow.md` |
| 提取某份课件的结构化知识 | `EXTRACT` | `modes/extract.md`, `references/extraction-schema.json`, `references/knowledge-taxonomy.md` |
| 跨课件合并、去重、建关系 | `SYNTHESIZE` | `modes/synthesize.md`, `references/knowledge-integration.md` |
| 写入 Obsidian、构建知识关联 | `PUBLISH` | `modes/publish.md`, `references/obsidian-writing.md` |
| 检查遗漏、公式、来源、断链 | `AUDIT` | `modes/audit.md`, `references/quality-checklist.md` |
| 新课件增量整合 | `UPDATE` | `modes/update.md` |
| 不确定 | 先 `INGEST`，再按输出决定 | — |

## 多课程工作区

处理多门课时，先读根目录 `registry.yaml`，再读 `courses/<course-id>/course.yaml`。所有 `work/` 路径都指 `courses/<course-id>/work/`，不得跨课程写入。

```text
registry.yaml
courses/<course-id>/
├── course.yaml        # 源目录、批次、哈希、统计
├── slug-map.json      # 中文文件名 → 稳定 slug
└── work/
    ├── parsed/<slug>/
    ├── pages/<slug>/
    ├── extract_input/<slug>.md
    ├── extracted/<slug>.json
    ├── synthesis-input.json
    ├── synthesis.json
    ├── slide_images/<slug>/
    └── history/            # 变更文件的旧解析
```

- 原始课件留在 `source_dir`，只读；不复制进项目。
- 每门课独立 `work/`；不要复用其他课程的中间产物。
- 共享交付库：`课程知识库/`，一门课一个顶层目录，全库一个 `.obsidian`。
- 跨课程不自动合并同名概念；跨课程链接用路径限定，例如 `[[课程名/02_知识点/概念名|概念名]]`。
- 每次 PUBLISH 后更新 `course.yaml`、`registry.yaml`、`00_总览/全部课程.md`。
- 新课程用 `course.py init` 创建；它会为中文文件名生成 `slug-map.json`。
- 确定性步骤用 `course.py ingest/slides/check/publish/audit`；EXTRACT 和 SYNTHESIZE 由 Agent 完成。
- 完整操作步骤见本目录 `modes/`；用户安装与产物位置说明见 `README.md`。

### 陌生/未初始化工作区（必须检查）

- 先运行 `python <skill-dir>/scripts/course.py doctor --json`，读取 `workspace.initialized` 与 `hints`。
- 若 `workspace.initialized` 为 `false`：**不要默默把当前目录当作工作区**。向用户确认目标仓库根目录，再使用显式 `--workspace <repo-root>` 执行 `init`；不要自行猜测或迁移目录。
- 若目录非空但没有 `registry.yaml`：提醒用户 `init` 会新增 `registry.yaml`、`courses/`、`课程知识库/`，不删除已有文件但可能重写索引；先确认并备份已有配置/索引，再初始化。
- 若 `source_dir` 不存在或不含 `.pptx/.pdf/.docx`：向用户报告 `source_files=0` 的 warning，不要继续假装有可处理课件。
- 新仓库初始化的标准顺序：`doctor --workspace <root>` → `init --workspace <root> --id ... --name ... --source ... --term ...` → `check`。


## 核心流程（必须按顺序）

> 多课程和自动化优先用 `scripts/course.py`（init / ingest / slides / check / publish / audit / index）；`modes/` 里的原始脚本命令是底层细节。

```text
INGEST → 页面完整性检查 → EXTRACT（逐页） → SYNTHESIZE（跨页/跨课件）
      → PUBLISH（草稿 → 审核 → 正式） → AUDIT → 记录限制
```

1. **INGEST**：用 Docling 解析，保留 md + json；生成 `pages.jsonl`；PPTX 补 OMML 公式；核对原始页数。
2. **EXTRACT**：逐页分类，输出符合 `extraction-schema.json` 的 JSON。每页必须有处理状态；EXAM 严格区分 explicit/inferred。
3. **SYNTHESIZE**：概念规范化、别名合并、保留多来源补充、检测矛盾、建立有证据的关系。
4. **PUBLISH**：先写草稿区，校验链接/YAML/来源，再发布；已有笔记按哈希保护。
5. **AUDIT**：页面覆盖、知识完整性、公式、来源、分类、去重、关系、链接、Obsidian 关系图可用性。
6. **UPDATE**：新课件先解析，再与已有概念匹配；只增量写入，不重写人工补充。

## 硬性规则

### 来源与页码

- 页码使用原始 PPTX 幻灯片号 / PDF 物理页号（1 起）。
- 不得用“转换后 PDF 的页号”推测原始幻灯片号。
- 每个定义、定理、公式、考点、例题必须有 `source.file` + `source.page`；公式和易误解内容必须有 `quote` 或页面图。
- Docling 的 `prov.page_no` 是权威页码；PPTX 中通常等于 `slide_index + 1`，以解析结果校验为准。

### 内容与生成分离

- `pages[].content`、`knowledge_items[].statement` 只能来自解析文本，允许压缩句式，不允许补充课件没有的事实/数值/条件。
- 模型归纳只写入 `concepts[]`、`relations[]`、笔记的“综合说明”区，并标注 `confidence`。
- 不得用生成的 Markdown 覆盖 `courses/<course-id>/work/` 下的原始解析结果。

### 例题挂接

- 每道例题必须写入 `related_concept_ids`，至少挂接一个知识点；不得只靠标题字面匹配。
- 挂接优先级：页归属（extraction 的 deck concept 覆盖该页）> 概念来源页 > 标题相似度兜底；仍失败时写入 `courses/<course-id>/work/example_links_manual.json`。
- 合并跨页例题时保留主题词，标题不得被截成“例1”“例6-2”这类无主题形式。
- 发布前运行 `scripts/link_examples.py --strict`，`unlinked` 必须为 0。

### 考点判定

- `explicit: true` 仅当原文出现“考点/考试重点/必考/重点掌握/考试要求/本章重点/本节重点”。
- “掌握/理解/熟悉/注意/小结”只能 `inferred: true`。
- 两者都必须有 `evidence`；没有原文依据不得标记。

### 写入安全

- 默认写 `99_待审核/drafts/`，不要直接写正式区；`build_obsidian.py` 只有显式 `--publish` 才写正式区。
- 写入前检查同名/近义概念；优先更新，不重复创建。
- 已有笔记仅在 `managed: true` 且 `generated_sha256` 匹配时更新；否则写冲突副本。
- `## 人工补充` 永远保留。
- 发布前运行 `scripts/audit_links.py`。

### 公式与图片

- PPTX 公式必须用 `scripts/omml_latex.py` 补结构；Docling 默认只保留公式文字。
- 图片型公式、扫描页、图片文字：标 `needs_review: true`，保留页面图，不猜。
- 不因公式“看起来对”就跳过人工抽查。

## 脚本

| 脚本 | 用途 |
|---|---|
| `scripts/course.py` | 课程工作区：init / ingest / slides / check / publish / audit / index / doctor / relocate / transform / sync-vault |
| `scripts/batch_parse.py` | INGEST：Docling + 页面分组 + OMML + 提取输入 |
| `scripts/docling_pages.py` | JSON → 逐页记录（标题/块/图片/表格） |
| `scripts/omml_latex.py` | PPTX OMML → LaTeX |
| `scripts/render_slide_images.py` | 渲染原始幻灯片页图；PowerPoint 引擎可正确渲染 Visio/OLE，officecli 为回退 |
| `scripts/build_extract_input.py` | 生成逐页 LLM 提取输入 |
| `scripts/normalize_formula_text.py` | 修复提取 JSON 中的旧公式粘连/空格 |
| `scripts/prepare_synthesis_input.py` | 汇总多份提取为紧凑整合输入 |
| `scripts/validate_extraction.py` | 校验 extraction JSON |
| `scripts/validate_synthesis.py` | 校验 synthesis JSON 与覆盖账本；`--strict-links` 要求例题全部挂接 |
| `scripts/link_examples.py` | 按页归属 + 人工映射 + 标题兜底，把例题挂接到知识点 |
| `scripts/build_obsidian.py` | 生成 Obsidian 笔记（默认草稿，显式 `--publish` 才写正式区；哈希保护；`--render-config`） |
| `scripts/audit_links.py` | YAML/断链/来源/孤立笔记/块锚点审计 |
| `scripts/transform_synthesis.py` | 对 synthesis 应用可回滚的命名变换（默认 dry-run） |
| `scripts/transforms.py` | 可复用文本/公式渲染变换（如 key_points 内联数学转 LaTeX） |
| `scripts/ckw_utils.py` | 原子写入、路径边界、跨平台工具解析 |

所有脚本只写项目目录或指定测试 Vault；默认不触碰用户现有笔记。

## 输出契约

- `courses/<course-id>/work/pages/<slug>/pages_enriched.jsonl`：原始解析的逐页事实层。
- `courses/<course-id>/work/extracted/<slug>.json`：逐页知识提取。
- `courses/<course-id>/work/synthesis.json`：跨课件整合结果。
- Obsidian：`00_课程总览` / `01_原始课件索引` / `02_知识点` / `03_考点索引` / `04_例题案例` / `05_知识图谱` / `06_处理记录` / `07_课件图` / `99_待审核`。`05_知识图谱` 只放 Obsidian 原生图谱入口/关系清单笔记，不存放 `.drawio` 等外部插件文件。
- 概念/例题笔记按来源页嵌入 `07_课件图/` 中的原始幻灯片图；图示、公式等视觉内容不靠文字猜。
- 每阶段写处理记录；失败必须记录，不能静默跳过。

## 写操作与 --force 安全提醒（智能体必读）

以下操作会修改配置、笔记或页图；**必须先向用户说明影响并取得明确同意**，不得自动追加：

- `course.py init --force`：重置已有 `course.yaml`（stats/batches 清空）；会先备份到 `backups/config-<时间>/`，返回的 `warnings`/`backups` 必须报告给用户。
- `course.py ingest --force`：重解析未变化文件；旧 `pages/`/`parsed/` 先归档到 `work/history/<时间>-force/`。
- `course.py slides --force`：原地覆盖已有页图，不自动备份旧图；仅在用户确认后执行。
- `build_obsidian.py --force`：绕过 `generated_sha256` 保护覆盖 `managed` 笔记；旧版本写到 `99_待审核/backups/force/`，报告含 `force_backups`。
- `course.py transform --write`：修改 `synthesis.json`；先备份到 `work/history/` 并重新校验。
- `course.py sync-vault --apply`：写入真实 Vault；先通过 staging 审计并生成 `backups/vault-<课程>-<时间>.tar.gz` 备份，默认 dry-run。
- `build_obsidian.py --publish` / `course.py publish`（非 `--draft`）：写入正式知识库目录；默认只写草稿。

执行上述任一操作前，先运行 dry-run/草稿并检查输出中的 `warnings`、`backups`、`conflicts`、`failed` 字段；出现冲突或失败立即停止并向用户汇报。

## 已知限制

- Docling 版本间对 PPTX OMML/OLE 的处理不同；公式与图形以原始页图核对为准。
- PPTX 内图片文字不做 OCR；扫描 PDF 的 OCR 阅读顺序可能错位。
- 未覆盖：VLM pipeline、复杂扫描公式、SmartArt、自定义印刷页码。
- 不要向用户承诺未经核对的准确率。

## 对用户必须说明的事项

- 原始材料路径（只读，不复制进项目、不上传云端）；
- 中间产物位置（`courses/<course-id>/work/`）与交付知识库位置（默认 `课程知识库/<课程名>/`）；
- 草稿、冲突与待审核位置（`99_待审核/`）；
- 环境检查结果与缺失依赖的手动安装步骤；
- 写入真实 Vault 前必须先获得用户确认（默认只写暂存/草稿区）。
