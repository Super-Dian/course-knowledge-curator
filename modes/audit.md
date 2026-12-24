# AUDIT — 质量审计

## 目标

检查“是否真的整理对了”，而不是“是否生成了文件”。所有结论必须可复核。

## 审计维度

| 维度 | 检查内容 | 证据来源 |
|---|---|---|
| 页面覆盖率 | 每份课件的 1..N 页是否都有记录 | `manifest.json`、`pages.jsonl` |
| 知识完整性 | 核心定义/定理/公式是否遗漏 | 抽样对照 `extract_input.md` 与笔记 |
| 公式准确性 | LaTeX 上下标、上划线、括号、符号 | 对照 OMML 输出与页面渲染图 |
| 来源准确性 | file/page 是否指向原文 | 逐条抽查 `source.page` + quote |
| 分类准确性 | 知识 vs 例题 vs 引入是否混淆 | 抽样 20 条 |
| 知识去重 | 是否出现同名/近义重复笔记 | 概念名/别名/公式聚类 |
| 关联准确性 | 是否仅因同页就建强关系 | 检查 `relations[].evidence` |
| 写入正确性 | YAML、wikilink、frontmatter | `audit_links.py` |
| 待审核 | 公式/图片/扫描页是否标出 | `needs_review` 列表 |
| 知识图谱 | MOC 使用说明、概念 tag、关系链接可解析 | frontmatter + wikilink |

## 命令

```bash
# 结构/链接/YAML
python <skill-dir>/scripts/audit_links.py --vault <vault>

# 页数与提取完整性
python <skill-dir>/scripts/validate_extraction.py \
  courses/<course-id>/work/extracted/<slug>.json --source-name "<原始文件名>"
```

## 抽样规则

- 每个课件至少 10 页；少于 10 页则全查。
- 必查：所有 explicit 考点页、所有公式页、所有图片页、所有 `needs_review` 页。
- 定义/定理条目：核对名称、定义、公式、条件、来源。
- 例题：核对题目、步骤、答案、来源；不能把例题当定理。
- 引入/背景：确认没有被误标为 CORE。

## 通过标准

- 原始页面 100% 进入处理清单。
- 核心定义与公式均可追溯到原文页码。
- explicit 考点有原文措辞；inferred 与 explicit 不混。
- 没有未标记的公式缺失或条件缺失。
- Obsidian wikilink 可解析；无断链；无重复概念笔记。
- MOC 提供 Obsidian 原生关系图过滤说明；概念带 `course/<slug>` tag，关系链接可解析。
- 所有失败/低置信项进入 `99_待审核`，不是静默跳过。

## 不通过时

1. 先修流程，不要用“已经生成笔记”当成功。
2. 公式问题：回到 OMML/页面图；不要手写猜测。
3. 来源问题：回到 `pages.jsonl` 的 `prov.page_no`。
4. 去重问题：回到 SYNTHESIZE，补别名/合并证据。
5. 写入问题：修脚本/模板，重跑草稿；不要手改正式笔记绕过。

## 输出

`06_处理记录/` 或用户指定目录下的审计报告，至少包含：

- 审计范围与抽样清单。
- 通过/不通过项。
- 每个失败的具体页码、原文、问题、处理。
- 已知限制。
- 是否允许发布。
