# PUBLISH — 写入 Obsidian 并构建知识关联

> 优先用 `course.py publish --course <id> --draft|--publish`；本节是底层参数细节。

## 目标

把 `synthesis.json` 变成可浏览的 Obsidian 知识库；知识图谱由 Obsidian 原生关系图与双向链接呈现。**先草稿、后正式；先暂存区、后用户 Vault。**

## 安全前置

1. 用户现有 Vault 只读保护：先写暂存区 `课程知识库/<课程名>/`（由 `registry.yaml` 的 `knowledge_base` 决定）；实验可用临时测试 Vault。
2. 写入正式 Vault 前必须得到用户明确同意；不得默认覆盖。
3. 备份：优先使用 `course.py sync-vault --apply`（自动生成 `backups/vault-<课程>-<时间>.tar.gz` 后再复制）；手动方式为先备份用户 Vault 中的对应课程目录。
4. 检查同名笔记、已有 `managed` 标记与 `generated_sha256`。

## 目标目录

```text
课程知识库/<课程名>/
├── 00_课程总览/<课程名>-MOC.md
├── 01_原始课件索引/<章>.md
├── 02_知识点/<概念>.md
├── 03_考点索引/考点清单.md
├── 04_例题案例/<例题>.md
├── 05_知识图谱/<课程名>-知识图谱.md   # Obsidian 原生图谱入口与关系清单
├── 06_处理记录/处理质量报告.md
├── 07_课件图/                  # 原始幻灯片页图
└── 99_待审核/待审核清单.md
```

可结合用户 Vault 现有风格调整目录名；不得破坏已有目录。

## 步骤

### 1. 生成草稿

先渲染原始幻灯片页图（图示、公式页复习必需）。`--engine auto` 在有 Microsoft PowerPoint 的 macOS 上走 PowerPoint→PDF→pdftoppm，能正确渲染 Visio/OLE；`--engine officecli` 为回退，但 OLE 会变成占位符：

```bash
python <skill-dir>/scripts/render_slide_images.py \
  --pptx "<课件.pptx>" --out courses/<course-id>/work/slide_images/<slug> --engine auto
```

再生成草稿：

```bash
python <skill-dir>/scripts/build_obsidian.py \
  --synthesis courses/<course-id>/work/synthesis.json \
  --extractions courses/<course-id>/work/extracted \
  --vault "<workspace>/课程知识库/<课程名>" \
  --slide-images courses/<course-id>/work/slide_images \
  --pages-dir courses/<course-id>/work/pages \
  --draft
```

草稿写到 `99_待审核/drafts/`；底层 `build_obsidian.py` 默认即草稿模式，需要 `--publish` 才写正式目录。

### 2. 草稿校验

```bash
python <skill-dir>/scripts/audit_links.py --vault "<workspace>/课程知识库"
```

- YAML 可解析。
- wikilink 全部可解析。
- 概念笔记有 `## 原始来源` 与页码。
- `managed` 笔记的哈希与内容一致（否则说明被人工改过）。

### 3. 人工抽样

至少抽查：

- 3 个定义/定理笔记：定义、公式、条件、来源页码。
- 2 个例题：题目、步骤、答案、来源。
- 1 个考点：explicit/inferred 判定与证据。
- MOC、考点清单、处理质量报告。

### 4. 发布

```bash
python <skill-dir>/scripts/build_obsidian.py \
  --synthesis courses/<course-id>/work/synthesis.json \
  --extractions courses/<course-id>/work/extracted \
  --vault "<workspace>/课程知识库/<课程名>" \
  --slide-images courses/<course-id>/work/slide_images \
  --pages-dir courses/<course-id>/work/pages \
  --publish
```

正式 Vault 同理，但必须先确认。

更新时：

- 只有 `managed: true` 且 `generated_sha256` 匹配才覆盖。
- 不匹配 → 写 `99_待审核/冲突/`，报告给用户。
- `## 人工补充` 原样保留。

### 5. 知识图谱（Obsidian 原生）

`05_知识图谱/<课程名>-知识图谱.md` 提供图谱入口与关系清单，说明如何用 Obsidian 原生关系图按 `tag:#course/<slug>` 或 `path:"<课程名>"` 过滤；概念笔记的前置/后续/关联知识链接自动成为图谱边。不生成 `.drawio` 等静态图文件。

### 6. 发布报告

记录：

- 写入/更新/冲突/跳过的笔记数。
- 断链、孤立笔记。
- 待审核项。
- 失败与限制。

## 禁止

- 未经确认直接写用户正式 Vault。
- 覆盖非 `managed` 笔记。
- 用生成内容覆盖 `courses/<course-id>/work/` 原始解析。
- 把 `needs_review` 项静默当已确认。
