---
type: concept
course: "{{course}}"
concept_type: "{{type}}"
aliases: {{aliases_yaml}}
exam: "{{exam_status}}"
confidence: "{{confidence}}"
needs_review: {{needs_review}}
managed: true
updated: "{{date}}"
tags:
  - course/{{course_slug}}
  - concept/{{type_slug}}
---

# {{name}}

{{#review_banner}}
> [!warning] 本笔记含 {{count}} 处待人工确认
{{#items}}
> - [[#^{{id}}|{{label}}]]：{{reason}}
{{/items}}

{{/review_banner}}

{{#definition}}
## 基本概念

{{definition}}
{{/definition}}

{{#key_points_markdown}}
## 核心要点

{{{key_points_markdown}}}
{{/key_points_markdown}}

{{#formulas_markdown}}
## 主要公式

{{{formulas_markdown}}}
{{/formulas_markdown}}

{{#knowledge_supplement}}
## 知识补充（标准表述）

> 以下为按标准教材知识补充/校订的表述（非课件原文），已列入《知识修补清单》供快速核对。

{{summary}}

{{#notes_markdown}}
{{{notes_markdown}}}
{{/notes_markdown}}

{{#formulas_markdown}}
{{{formulas_markdown}}}
{{/formulas_markdown}}
{{/knowledge_supplement}}

{{#conditions_markdown}}
## 适用条件

{{{conditions_markdown}}}
{{/conditions_markdown}}

{{#derivation}}
## 推导与证明

{{derivation}}
{{/derivation}}

{{#properties_markdown}}
## 典型性质

{{{properties_markdown}}}
{{/properties_markdown}}

{{#examples_block}}
## 典型例题

{{#items}}
### {{title}}

- 题目：{{problem}}
{{#steps}}
- 步骤：{{.}}
{{/steps}}
- 答案：{{answer}}
- 来源：{{source}}
{{/items}}
{{/examples_block}}

{{#example_links_block}}
## 相关例题

{{#items}}
- {{.}}
{{/items}}
{{/example_links_block}}

{{#exam}}
## 考试重点与易错点

- 判定：{{status_label}}
- 依据：{{evidence}}
{{#pitfalls}}
- 易错点：{{.}}
{{/pitfalls}}
{{/exam}}

{{#scope}}
## 考试范围

- 判定：{{label}}
- 依据：{{evidence}}
{{/scope}}

## 知识关系

{{#prerequisites}}
- 前置知识：{{.}}
{{/prerequisites}}
{{#followups}}
- 后续知识：{{.}}
{{/followups}}
{{#related}}
- 关联知识：{{.}}
{{/related}}

{{#source_images_block}}
## 原始课件图

{{#items}}
### {{file}} · 第 {{page}} 页

![[{{image_name}}|640]]

{{/items}}
{{/source_images_block}}

{{#example_figures_block}}
## 例题原页图（图片解析问题，直接看图）

{{#items}}
### {{file}} · 第 {{page}} 页

![[{{image_name}}|640]]

{{/items}}
{{/example_figures_block}}

{{#sources_markdown}}
## 原始来源

{{{sources_markdown}}}
{{/sources_markdown}}

{{#review_markdown}}
## 待人工确认（未定位到具体段落）

{{{review_markdown}}}
{{/review_markdown}}

> [!info] 生成说明
> 本笔记由 `course-knowledge-curator` 生成，`managed: true` 区块可被更新；
> 人工补充请写在 `## 人工补充` 下，UPDATE 模式不会覆盖。
