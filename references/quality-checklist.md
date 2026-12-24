# 质量检查清单（Quality Checklist）

> 用法：每轮 INGEST / EXTRACT / SYNTHESIZE / PUBLISH 后逐项打勾。任何一项“未通过”都必须写入报告，不能静默跳过。

## A. 页面覆盖

- [ ] 每份课件的 `page_count` 与原始 PPTX slide 数 / PDF 物理页数一致。
- [ ] `parsed_page_count == page_count`。
- [ ] `pages[]` 页码连续 1..N，无重复、无缺失。
- [ ] 空白页、过渡页、目录页、纯图页都有记录与 `page_type`。
- [ ] 页脚页码没有被误当成知识内容。

证据：`manifest.json`、`pages.jsonl`、`validate_extraction.py`。

## B. 文本与结构

- [ ] 标题、段落、列表层级基本保留。
- [ ] 阅读顺序与幻灯片顺序一致（按 `slide-N` / `page_no`）。
- [ ] 没有整页漏读；低文本页已标记。
- [ ] 表格内容可用；复杂表格已标 `needs_review`。

## C. 公式

- [ ] PPTX 已运行 `omml_latex.py`；`omml_report.json` 有公式数。
- [ ] 公式 LaTeX 结构完整（上下标、上划线、分式、括号）。
- [ ] 公式与知识点正确关联，没有把例题中间式当定理。
- [ ] 图片公式/扫描公式已标 `needs_review` 并保留页面图。
- [ ] 至少抽查 10 个公式对照原始幻灯片。

证据：`pages_enriched.jsonl`、`omml_report.json`、幻灯片截图。

## D. 知识提取

- [ ] 每页有 `processing_status: processed`。
- [ ] 定义/定理/公式/推导/条件/例题/引入/练习没有混为一类。
- [ ] 一个定义或一条定律没有被塞进“大杂烩”条目。
- [ ] `statement` 没有补充课件没有的事实/数值/条件。
- [ ] `source.quote` 是原文短句。
- [ ] `source.page` 与所在页一致。
- [ ] `needs_review` 项有 `review_reason`。

## E. 考点

- [ ] `explicit: true` 的条目原文含“考点/考试重点/必考/重点掌握/考试要求/本章重点/本节重点”。
- [ ] “掌握/理解/熟悉/注意/小结”只标 `inferred`。
- [ ] 每条都有 `evidence`；没有原文依据的没有标记。
- [ ] 考点清单中 explicit 与 inferred 分表。
- [ ] 没有把模型判断写成教师明确考点。

## F. 跨课件整合

- [ ] 同名概念已合并；异名同义只在有证据时合并。
- [ ] 每个提取 item 有去向（mapped/duplicate/non_knowledge/pending）。
- [ ] 多来源补充都保留，没有只留一份。
- [ ] 公式/条件冲突进入 `contradictions[]`，没有静默选一个。
- [ ] 关系有文字证据；没有仅因同页就建强关系。
- [ ] 不确定的合并/关系标 `needs_review`。

## G. Obsidian 写入

- [ ] 先写草稿区，后发布。
- [ ] YAML 可解析；`type`/`course`/`managed` 等字段完整。
- [ ] wikilink 全部可解析；无断链。
- [ ] 概念笔记有 `## 原始来源` 与页码。
- [ ] 没有重复概念笔记。
- [ ] 已有非 `managed` 笔记未被覆盖。
- [ ] `generated_sha256` 不匹配时写冲突副本。
- [ ] `## 人工补充` 保留。
- [ ] `99_待审核` 列出所有低置信/冲突项。

## H. 知识图谱（Obsidian 原生）

- [ ] MOC 给出 Obsidian 原生关系图使用说明（按 `tag:#course/<slug>` 或课程路径过滤）。
- [ ] 概念笔记都带 `course/<slug>` tag，且前置/后续/关联知识使用可解析的 wikilink。
- [ ] `05_知识图谱` 只包含 Obsidian 原生图谱入口/关系清单笔记，不依赖外部插件，不存放空壳 `.drawio`。

## I. 报告

- [ ] 每阶段有处理记录。
- [ ] 失败文件、页、公式、图片都列出。
- [ ] 没有“准确率 100%”之类未经验证的承诺。
- [ ] 已知限制写清楚。
- [ ] 数据本地性说明（是否联网/下载模型/上传）。

## 通过标准

- A–F 全部通过，G–H 无错误（警告需记录），I 完整。
- 任何一项不通过：先修流程，再重跑；不能因为“已经生成文件”判定成功。
