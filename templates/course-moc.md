---
type: course-moc
course: "{{course}}"
status: draft
updated: "{{date}}"
tags:
  - course/{{course_slug}}
  - moc
---

# {{course}} · 课程总览（MOC）

> 本页是课程知识库入口。知识点笔记、原始课件索引、考点清单与知识图谱均从本页链接。

## 课程概览

- 课程：{{course}}
- 已整理课件：{{deck_count}} 份 / {{page_count}} 页
- 知识点：{{concept_count}} 个
- 明确考点：{{explicit_exam_count}} 个；推测重点：{{inferred_exam_count}} 个
- 待审核：{{pending_count}} 项

## 章节结构

{{#chapters}}
### {{name}}

- 原始课件：{{deck_links}}
- 核心知识：{{concept_links}}
- 本章考点：{{exam_links}}

{{/chapters}}

## 核心知识地图

{{#concept_groups}}
- {{group_name}}：{{concept_links}}
{{/concept_groups}}

## 课程重点与考点

{{#exam_links}}
- {{link}} — {{status_label}}
{{/exam_links}}

## 索引

- [[{{course}}-考点清单]]
- [[{{course}}-处理质量报告]]
- [[{{course}}-待审核清单]]

## 知识图谱（Obsidian 原生）

- 图谱入口：[[{{course}}-知识图谱]]
- **本课程关系图**：打开命令面板 →「关系图谱：打开图谱视图」，在搜索框输入 `tag:#course/{{course_slug}}`（或 `path:"{{course}}"`），即可只显示本课程的知识点与链接关系。
- **局部图谱**：在任意知识点笔记中打开「关系图谱：打开局部图谱」，查看该概念的前置、后续与关联知识。
- **层级浏览**：使用上方「核心知识地图」与各章节的知识点链接。

## 原始课件

{{#deck_links}}
- {{link}}
{{/deck_links}}

## 尚未完成 / 待审核

{{#pending}}
- {{.}}
{{/pending}}

## 维护说明

- 原始解析结果位于课程项目的 `work/`，本笔记只保存整理后的知识。
- 更新课件时先运行 AUDIT，再运行 UPDATE；不要手工覆盖带 `managed: true` 的区块。
