# Course Knowledge Curator

将大学课程课件（PPTX / PDF / DOCX）整理为可回溯的 Obsidian 课程知识库：逐页解析、结构化提取、跨课件整合、生成知识点/例题/考点/索引笔记与 Obsidian 原生图谱入口，并提供草稿、审计与增量更新流程。

> 智能体使用说明见 [SKILL.md](SKILL.md) 与 `modes/`、`references/`。本文件面向用户，说明安装、环境、材料与产物位置。

## 1. 环境要求

- Python **3.10–3.12**（推荐独立虚拟环境）
- 必需 Python 包：`docling`（>=2.156,<3）、`yaml`、`pystache`、`jsonschema`、`Pillow`、`pypdf`
- PDF/扫描 PDF 可选：`onnxruntime`（RapidOCR）
- 页图渲染：以下任一引擎
  - Microsoft PowerPoint（macOS，效果最好，能渲染 Visio/OLE）
  - LibreOffice（`soffice`）
  - officecli（跨平台回退）
- `pdftoppm`（poppler-utils，用于 PDF / PowerPoint / LibreOffice 页图栅格化）
- Obsidian 桌面端（可选；用于查看笔记与原生关系图）

### 初始化 Python 环境（示例）

```bash
uv venv --python 3.12 .venv
# macOS/Linux:
uv pip install --python .venv/bin/python docling onnxruntime pypdf reportlab pillow jsonschema pystache
# Windows:
# uv pip install --python .venv\Scripts\python.exe docling onnxruntime pypdf reportlab pillow jsonschema pystache
```

安装后运行自检：

```bash
python scripts/course.py doctor --json
```

`doctor` 会检查 Python 版本、核心包、Docling、pdftoppm、可用渲染引擎、知识库路径和课程 `source_dir`，并输出 `hints` 告诉你缺少的依赖如何手动安装。若使用 `--ocr` 处理扫描 PDF，还需要 `rapidocr` + `onnxruntime`。

## 2. 安装 Skill

本 Skill 是一个标准目录（包含 `SKILL.md`、`scripts/`、`modes/`、`references/`、`templates/`、`tests/`），无需编译，直接复制目录或软链接即可。

### Claude Code

个人级（所有项目可用）：

```bash
mkdir -p ~/.claude/skills
cp -R course-knowledge-curator ~/.claude/skills/course-knowledge-curator
# 或软链接：ln -sfn "$PWD/course-knowledge-curator" ~/.claude/skills/course-knowledge-curator
```

项目级（团队共享，推荐提交到仓库）：

```bash
mkdir -p .claude/skills
cp -R /path/to/course-knowledge-curator .claude/skills/course-knowledge-curator
```

重启 Claude Code 或运行 `/reload-skills`；可用 `/skills` 查看是否已发现。

### Codex（CLI / Codex 系列 Agent Skills 目录）

按 Agent Skills 目录约定放置（项目级或用户级均可）：

```bash
# 用户级（默认 CODEX_HOME 为 ~/.codex）
mkdir -p ~/.codex/skills
cp -R course-knowledge-curator ~/.codex/skills/course-knowledge-curator

# 或项目级
mkdir -p .codex/skills
cp -R /path/to/course-knowledge-curator .codex/skills/course-knowledge-curator
```

若设置了 `CODEX_HOME`，用户级目录为 `$CODEX_HOME/skills/course-knowledge-curator/`。新开 Codex 会话后检测是否加载；不同 Codex 版本对 Skills 的发现方式可能不同，**若当前版本尚未启用 skills 自动发现**，在项目根目录的 `AGENTS.md` 中加入本目录路径与读取 `SKILL.md` 的提示即可作为兜底：

```markdown
处理课程课件时，请先读取 `.codex/skills/course-knowledge-curator/SKILL.md` 并遵循其中流程。
```

Skill 的 `SKILL.md` 仅使用标准 `name` / `description` 等元数据，Claude Code 与 Codex 共用同一个目录结构即可。

### npx skills 安装

本 Skill 按通用 Agent Skills 目录布局提供 `SKILL.md`，并包含 npm 包装清单 `package.json`，可由社区 CLI [`skills`](https://github.com/vercel-labs/skills) 发现/安装（需要 Node.js >= 22.20；这是第三方 CLI，本 Skill 不捆绑它）：

```bash
# 从 GitHub 仓库安装（npx skills CLI 会自行检测/管理安装到哪些 agent，无需显式指定 -a）
npx skills add Super-Dian/course-knowledge-curator --skill course-knowledge-curator

# 先预览可发现的技能
npx skills add Super-Dian/course-knowledge-curator --list

# 或从本地目录安装
npx skills add ./course-knowledge-curator --skill course-knowledge-curator

# 安装交付副本时，把包含 course-knowledge-curator/ 的父目录作为本地 source
npx skills add ./deliverables/01_Skill --skill course-knowledge-curator
```

- `npx skills add` 会按 CLI 与已检测/选择的 agent 自行管理安装目标（项目 `.agents/skills/` 及对应 agent 目录）；无需在命令里写 `-a claude-code` / `-a codex`。
- 可按 CLI 提示选择用户级或项目级；`--list` 可先预览可发现技能；`-y` 用于非交互环境。
- 如果从 npm 包同步：把本 Skill 目录作为 npm 包发布后（`package.json` 已含文件白名单），可在项目里 `npm install -D course-knowledge-curator && npx skills sync -y`；当前仓库不自动发布 npm 包。
- 该 CLI 默认可能发送匿名遥测；可设置 `DISABLE_TELEMETRY=1` 或 `DO_NOT_TRACK=1`。

## 3. 告诉 Skill 你的课件在哪里

先把原始课件放好（原始文件只读，Skill 不会复制进项目，也不会上传到云端）：

```text
<你的课件目录>/
├── 第1章-概述.pptx
├── 第2章-示例.pptx
└── ...
```

初始化工作区/课程后，Skill 会读取课件目录并把所有中间产物写到工作区：

```bash
python scripts/course.py init \
  --id demo-course \
  --name 示例课程 \
  --source "<你的课件目录>" \
  --term 2026-fall \
  --json
```

- 对陌生/非空目录先运行 `doctor --workspace <repo-root> --json`，读取 `workspace.initialized` 与 `hints`；没有 `registry.yaml` 时不要默认当前目录就是工作区。
- 工作区内生成 `registry.yaml`、`courses/<id>/course.yaml`、`courses/<id>/work/`；非空工作区初始化前注意备份已有索引/配置。
- `source` 目录不存在或没有 `.pptx/.pdf/.docx` 时 `init` 默认失败；确认要创建空课程时才可显式加 `--allow-empty-source`。
- 换设备或移动目录后，用 `course.py relocate --course <id> --source <新路径>` 修复路径。
- `source_dir` 只读；课件内容不离开本机（Docling 首次解析 PDF 可能从 Hugging Face 下载模型权重）。

## 4. 产物在哪里

```text
<workspace>/
├── registry.yaml                 # 课程索引与知识库路径配置
├── courses/<course-id>/
│   ├── course.yaml               # 源目录、批次、哈希、统计
│   ├── slug-map.json             # 原始文件名 → 稳定 slug
│   └── work/
│       ├── parsed/               # Docling 原始解析（md + json + 图片）
│       ├── pages/                # 逐页事实层（pages_enriched.jsonl + manifest）
│       ├── extract_input/        # 逐页提取输入
│       ├── extracted/            # 逐页结构化提取 JSON
│       ├── synthesis.json        # 跨课件知识整合结果
│       ├── slide_images/         # 原始幻灯片页图
│       ├── reports/              # 构建报告
│       └── history/              # 变更/变换前的旧版本备份
├── 课程知识库/                   # 默认交付知识库（可在 registry.yaml 的 knowledge_base 改写）
│   └── <课程名>/
│       ├── 00_课程总览/          # MOC
│       ├── 01_原始课件索引/
│       ├── 02_知识点/
│       ├── 03_考点索引/
│       ├── 04_例题案例/
│       ├── 05_知识图谱/          # Obsidian 原生图谱入口与关系清单（不放 .drawio）
│       ├── 06_处理记录/
│       ├── 07_课件图/
│       └── 99_待审核/            # drafts / 冲突 / 待审核清单
└── backups/                      # sync-vault 生成的备份
```

- 默认是**草稿优先**：`build_obsidian.py` 不传 `--publish` 时只写 `99_待审核/drafts/`。
- 破坏性/覆盖性选项：`init --force`、`ingest --force`、`slides --force`、`build_obsidian.py --force`、`transform --write`、`sync-vault --apply`、`publish --publish`。执行前请确认输出警告；需要备份的操作会写入 `backups/` 或 `work/history/`，`--force` 前建议先备份。
- 写入已有笔记受 `managed: true` + `generated_sha256` 保护；`## 人工补充` 永远保留；不匹配时写冲突副本。
- 写入用户真实 Obsidian Vault 前需要用户确认；推荐使用 `course.py sync-vault --course <id> --target <Vault路径>`（默认 dry-run，`--apply` 先备份再复制，不删除手工笔记）。

## 5. 典型用法

在 Claude Code / Codex 中直接说：

```text
把这门课的课件整理进 Obsidian：
课件目录：<路径>
课程名：<课程名>
使用 course-knowledge-curator，按 AUTOPILOT 流程执行到 audit。
```

或让 Agent 按 `modes/autopilot.md` 逐步运行：

```text
doctor → init → ingest → slides → check → EXTRACT → SYNTHESIZE
→ publish --draft → 审核 → publish --publish → audit
```

## 6. 定制渲染与批量变换

- 在 `courses/<id>/course.yaml` 中配置 `render:`，例如将核心要点里的内联数学渲染为 LaTeX：

  ```yaml
  render:
    key_points_math: latex
  ```

  下次 `course.py publish` 时会自动应用。
- 需要对 `work/synthesis.json` 做可回滚的数据变换时：

  ```bash
  python scripts/course.py transform --course <id> --name key_points_inline_math --json
  # 确认预览后写入（自动备份到 work/history/ 并重新校验）：
  python scripts/course.py transform --course <id> --name key_points_inline_math --write --json
  ```

## 7. 测试

```bash
python -m unittest discover -s tests -p 'test_*.py' -v
```

## 8. 已知限制

- 图片型公式、复杂扫描公式、SmartArt、自定义印刷页码无法完全自动还原；相关条目会标记 `needs_review` 并保留/引用原始页图，需人工核对。
- PPTX 内图片文字不做 OCR。
- 扫描 PDF 的 OCR 阅读顺序可能错位。
- 跨平台渲染依赖见第 1 节；没有可用渲染引擎或 `pdftoppm` 时，`doctor` 会提示手动安装。
- 不承诺对所有课件的准确率；请以源页码与原始页图核对结果。

## 9. License

MIT（见 `LICENSE`）。
