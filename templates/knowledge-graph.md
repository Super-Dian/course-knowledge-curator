---
type: graph-guide
course: "{{course}}"
managed: true
updated: "{{date}}"
tags:
  - course/{{course_slug}}
  - graph
---

# {{course}} · 知识图谱

> 本课程不使用 Draw.io 等外部插件。知识图谱由 **Obsidian 原生关系图** 与概念笔记中的双向链接（前置/后续/关联知识）构成。

## 打开本课程图谱

1. 打开命令面板（`Cmd/Ctrl + P`）→「关系图谱：打开图谱视图」。
2. 在搜索框输入 `tag:#course/{{course_slug}}`（或 `path:"{{course}}"`），即可只显示本课程的知识点与关系。
3. 在任意知识点笔记中打开「关系图谱：打开局部图谱」，可查看该概念的前置、后续与关联知识。

## 入口

- 课程总览：[[{{course}}-MOC]]
- 考点清单：[[{{course}}-考点清单]]
- 待审核清单：[[{{course}}-待审核清单]]

## 核心知识关系

{{#relations}}
- [[{{from_}}]] —{{label}}→ [[{{to_}}]]
{{/relations}}

{{^relations}}
- 暂无可展示的文字关系；请以概念笔记末尾的「知识关系」与 Obsidian 关系图视图为准。
{{/relations}}
