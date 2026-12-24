---
type: processing-report
course: "{{course}}"
updated: "{{date}}"
tags:
  - course/{{course_slug}}
  - quality
---

# {{course}} · 处理质量报告

## 页面覆盖

| 课件 | 原始页 | 解析页 | 覆盖率 | 空页 | 低文本页 |
|---|---:|---:|---:|---:|---:|
{{#decks}}
| {{file}} | {{page_count}} | {{parsed_page_count}} | {{coverage}}% | {{empty_count}} | {{low_text_count}} |
{{/decks}}

## 知识提取

- 知识点总数：{{item_count}}
- 按类型：{{type_counts}}
- 待审核：{{review_count}}
- 无知识点的页面：{{no_item_pages}}

## 公式与图片

- 公式总数：{{formula_count}}
- 公式待审核：{{formula_review_count}}
- 图片页：{{picture_pages}}
- 图片/表格识别异常：{{asset_issues}}

## 来源与链接

- 来源页码缺失：{{missing_source}}
- 断链：{{broken_links}}
- 孤立笔记：{{orphans}}

## 失败与限制

{{#failures}}
- {{.}}
{{/failures}}
