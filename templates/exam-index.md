---
type: exam-index
course: "{{course}}"
updated: "{{date}}"
tags:
  - course/{{course_slug}}
  - exam
---

# {{course}} · 考点清单

> 严格区分教师明确考点（explicit）与模型推测重点（inferred）。没有原文依据的条目不进入本表。

## 教师明确考点（explicit）

| 考点 | 类型 | 来源 | 原始依据 |
|---|---|---|---|
{{#explicit}}
| [[{{note_name}}]] | {{type}} | {{source}} | {{evidence}} |
{{/explicit}}

## 推测重点（inferred）

> 依据“掌握 / 理解 / 熟悉 / 注意”等强调语，**不是**教师明确点名考点。

| 知识点 | 类型 | 来源 | 依据 |
|---|---|---|---|
{{#inferred}}
| [[{{note_name}}]] | {{type}} | {{source}} | {{evidence}} |
{{/inferred}}

{{#has_scope}}
## {{scope_section_title}}

> 来源：[[{{scope_note}}]]。{{scope_description}}

### {{scope_required_label}}（{{scope_required_count}}）

| 知识点 | 依据 |
|---|---|
{{#scope_required}}
| [[{{note_name}}]] | {{evidence}} |
{{/scope_required}}

### {{scope_optional_label}}{{scope_optional_count}}）

| 知识点 | 依据 |
|---|---|
{{#scope_optional}}
| [[{{note_name}}]] | {{evidence}} |
{{/scope_optional}}

### {{scope_excluded_label}}（{{scope_excluded_count}}）

| 知识点 | 依据 |
|---|---|
{{#scope_excluded}}
| [[{{note_name}}]] | {{evidence}} |
{{/scope_excluded}}

{{/has_scope}}

## 统计

- 明确考点：{{explicit_count}}
- 推测重点：{{inferred_count}}
- {{scope_required_stat}}：{{scope_required_count}}
- {{scope_optional_stat}}：{{scope_optional_count}}
- {{scope_excluded_stat}}：{{scope_excluded_count}}
- 待人工确认：{{pending_count}}
