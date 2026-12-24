# Obsidian 写入规范

> 语法细节调用已安装的 `obsidian-markdown` Skill；本文件规定本流程的目录、frontmatter、覆盖保护与发布流程。

## 1. 目录

```text
<vault>/课程知识库/<课程>/
├── 00_课程总览/
├── 01_原始课件索引/
├── 02_知识点/
├── 03_考点索引/
├── 04_例题案例/
├── 05_知识图谱/          # Obsidian 原生图谱入口/关系清单（不放 .drawio）
├── 06_处理记录/
├── 07_课件图/          # 原始幻灯片页图（复习看图用）
└── 99_待审核/
```

- 先看用户 Vault 现有命名风格；若已有 `02_知识点` 等目录，复用，不另建一套。
- 不移动、不重命名用户已有目录与笔记。
- 实验阶段写入测试 Vault 副本；正式写入必须确认。
- 知识图谱使用 Obsidian 原生关系图：`05_知识图谱` 只放入口说明与关系清单笔记，不依赖 Draw.io 插件。
- 渲染定制：可在 `course.yaml` 的 `render:` 下配置（如 `key_points_math: latex`）；数据级批量变换使用 `course.py transform`（默认 dry-run，写入前备份并重新校验）。

## 2. Frontmatter

概念笔记示例：

```yaml
---
type: concept
course: 示例课程
concept_type: DEFINITION
aliases: ["开关函数"]
exam: explicit
confidence: high
needs_review: false
managed: true
generated_sha256: "..."
updated: 2026-12-04
tags: [course/digital-circuits, concept/definition]
---
```

- `managed: true` 表示该笔记由本 Skill 管理。
- `generated_sha256` 是**生成正文**（不含 `## 人工补充`）的哈希。
- `exam` 只允许 `explicit` / `inferred` / `none`。
- 不在 frontmatter 写来源页码数组；页码写在正文 `## 原始来源`，便于阅读。

## 3. 链接

- 概念之间用 `[[概念名]]`；文件名必须与链接名一致。
- 别名放 frontmatter `aliases`，不要靠别名做链接。
- MOC/课件索引/考点清单必须链接到概念笔记。
- 例题笔记链接回概念。
- 发布前用 `audit_links.py` 解析所有 wikilink；断链为错误。

## 4. 覆盖保护

写入逻辑：

1. 文件不存在 → 新建。
2. 文件存在且 `managed: true`：
   - `generated_sha256` 匹配 → 更新生成正文，保留 `## 人工补充`。
   - 不匹配 → 认为有人工修改，写 `99_待审核/冲突/<相对路径>.md`，不覆盖。
3. 文件存在且非 `managed` → 不覆盖，写冲突副本。
4. `--force` 只用于确认过的生成笔记；仍保留 `## 人工补充`。

## 5. 人工补充

- 固定标题：`## 人工补充`
- 该标题到文件末尾的内容永远原样保留。
- 生成内容不要写进该区。
- 更新后人工补充仍在原位置。

## 6. 草稿与发布

```bash
# 草稿
build_obsidian.py ... --draft

# 校验
audit_links.py --vault <vault>

# 发布
build_obsidian.py ... --publish
```

- 草稿写 `99_待审核/drafts/`。
- 发布前至少抽查：3 个概念、2 个例题、1 个考点、MOC、质量报告。
- 发布报告写入 `build-report.json`。

## 7. 命名

- 去掉 `\ / : * ? " < > | # ^ [ ]`。
- 同名冲突加 ` (2)`。
- 概念名优先用教师/教材正式名称。
- 章节目录名与课件标题一致（保留“第1章 示例章节”这类）。

## 8. 来源回溯

每个概念必须有：

```markdown
## 原始来源

- 第1章-示例课件.pptx：第 9 页
- 第2章-示例课件.pptx：第 12 页
```

- 公式、定理、易误解内容必须有 quote 或页面图。
- 来源页码是原始页，不是转换页。
- `needs_review` 项在正文中显示待确认原因。
- 块级待审核：每个 `review_blocks` 对应的段落/列表项/公式用 Obsidian callout 包裹，并附 `^rbN` 块锚点；笔记顶部生成待审核汇总 callout；`99_待审核` 清单使用 `[[笔记#^rbN|...]]` 深链。

## 9. 不要做

- 不要用生成笔记覆盖 `courses/<course-id>/work/` 原始解析。
- 不要把 `needs_review` 项写成确定结论。
- 不要创建“空壳笔记”（只有标题没有来源/内容）。
- 不要为了减少笔记数量合并不同概念。
