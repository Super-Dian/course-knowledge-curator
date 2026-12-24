---
type: lecture-index
course: "{{course}}"
chapter: "{{chapter}}"
source_file: "{{source_file}}"
source_type: "{{source_type}}"
page_count: {{page_count}}
status: draft
updated: "{{date}}"
tags:
  - course/{{course_slug}}
  - lecture
---

# {{chapter}} · 原始课件索引

## 源文件

- 文件：`{{source_file}}`
- 类型：{{source_type}}
- 页数：{{page_count}}
- 解析页数：{{parsed_page_count}}
- 页面覆盖率：{{coverage}}%
- 解析工具：Docling {{docling_version}} + OMML 公式补丁

## 页面处理索引

| 页 | 标题 | 页面类型 | 知识点 | 公式 | 置信度 | 待审核 |
|---:|---|---|---:|---:|---|---|
{{#pages}}
| {{page_number}} | {{title}} | {{page_type}} | {{item_count}} | {{formula_count}} | {{confidence}} | {{review}} |
{{/pages}}

## 本讲知识点

{{#items}}
- {{type_label}}：[[{{note_name}}]]（p{{page}}）
{{/items}}

## 本讲例题

{{#examples}}
- [[{{note_name}}]]（p{{page}}）
{{/examples}}

## 解析异常

{{#issues}}
- p{{page}}：{{issue}}
{{/issues}}
