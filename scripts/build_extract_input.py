#!/usr/bin/env python3
"""Build a page-delimited markdown file for LLM knowledge extraction."""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("pages_jsonl")
    ap.add_argument("out_md")
    ap.add_argument("--source-file", required=True)
    ap.add_argument("--course", default="")
    ap.add_argument("--chapter", default="")
    args = ap.parse_args()

    records = [json.loads(l) for l in Path(args.pages_jsonl).read_text(encoding="utf-8").splitlines() if l.strip()]
    lines = [
        f"# 提取输入：{args.source_file}",
        "",
        f"- course: {args.course}",
        f"- chapter: {args.chapter}",
        f"- pages: {len(records)}",
        "",
        "> 仅依据下列逐页文本提取。图片仅给出位置标记，不得猜测图片内容；",
        "> 公式来自 PPTX OMML 自动转换，若明显异常请标记 needs_review。",
        "",
    ]
    for r in records:
        lines.append(f"## PAGE {r['page_number']}")
        lines.append(f"TITLE: {r.get('title') or '（无标题）'}")
        pics = r.get("picture_count", 0)
        tabs = r.get("table_count", 0)
        lines.append(f"META: pictures={pics} tables={tabs} chars={r.get('char_count', 0)}")
        for b in r.get("blocks", []):
            kind = b.get("kind", "")
            text = (b.get("text") or "").strip()
            if kind == "picture":
                lines.append(f"[图片 bbox={b.get('bbox')}]")
            elif kind == "table":
                lines.append(f"[表格] {text}")
            else:
                lines.append(f"[{kind}] {text}")
        for f in r.get("formulas", []):
            lines.append(f"[公式] {f}")
        lines.append("")
    Path(args.out_md).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out_md).write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {args.out_md} ({len(records)} pages)")


if __name__ == "__main__":
    main()
