#!/usr/bin/env python3
"""AUDIT: validate an Obsidian course knowledge base without obsidian-cli."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

import yaml


def split_frontmatter(text: str) -> tuple[dict, str]:
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---\n", 4)
    if end == -1:
        return {}, text
    try:
        meta = yaml.safe_load(text[4:end]) or {}
    except yaml.YAMLError:
        meta = {"_yaml_error": True}
    return meta, text[end + 5:]


def split_manual(body: str) -> tuple[str, str]:
    idx = body.find("\n## 人工补充")
    return (body[:idx], body[idx:]) if idx != -1 else (body, "")


def normalize_body(body: str) -> str:
    return re.sub(r"\n{3,}", "\n\n", body.strip())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--vault", required=True)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    vault = Path(args.vault).expanduser()
    files = sorted(p for p in vault.rglob("*.md")
                   if "99_待审核/drafts" not in str(p) and "99_待审核/冲突" not in str(p)
                   and "99_待审核/backups" not in str(p))
    stems = {p.stem for p in files}
    all_names = {p.name for p in vault.rglob("*") if p.is_file()}
    note_texts: dict[str, str] = {}
    for p in files:
        note_texts.setdefault(p.stem, p.read_text(encoding="utf-8"))
    errors, warnings = [], []
    incoming: dict[str, int] = {}
    for p in files:
        text = p.read_text(encoding="utf-8")
        meta, body = split_frontmatter(text)
        rel = str(p.relative_to(vault))
        if meta.get("_yaml_error"):
            errors.append(f"{rel}: YAML frontmatter parse error")
        if meta.get("managed"):
            stored = meta.get("generated_sha256")
            if stored:
                gen, _ = split_manual(body)
                if hashlib.sha256(normalize_body(gen).encode("utf-8")).hexdigest() != stored:
                    warnings.append(f"{rel}: generated body changed since last write (manual edit?)")
        for raw in re.findall(r"\[\[([^\]]+)\]\]", text):
            raw = raw.rstrip("\\").strip()
            linkpart = raw.split("|", 1)[0].strip()
            if "#" in linkpart:
                target, fragment = linkpart.split("#", 1)
                target, fragment = target.strip(), fragment.strip()
            else:
                target, fragment = linkpart.strip(), ""
            if target.endswith(".md"):
                target = target[:-3]
            en = Path(target.rstrip("\\")).name if target else ""
            if not target:
                if fragment.startswith("^"):
                    anchor = fragment[1:]
                    if not re.search(r"(?:^|\n)\^" + re.escape(anchor) + r"(?:\s|$)", text):
                        errors.append(f"{rel}: broken block link [[#{fragment}]]")
                continue
            incoming[en] = incoming.get(en, 0) + 1
            if en in stems or target in all_names:
                if fragment.startswith("^") and en in note_texts:
                    anchor = fragment[1:]
                    if not re.search(r"(?:^|\n)\^" + re.escape(anchor) + r"(?:\s|$)", note_texts[en]):
                        errors.append(f"{rel}: broken block link [[{target}#{fragment}]]")
                continue
            if (vault / f"{target}.md").is_file():
                continue
            errors.append(f"{rel}: broken wikilink [[{target}]]")
        if meta.get("type") == "concept":
            if "## 原始来源" not in body:
                errors.append(f"{rel}: concept note missing 原始来源")
            elif not re.search(r"第\s*\d+\s*页", body):
                errors.append(f"{rel}: 原始来源 has no page number")
            if meta.get("needs_review") is not True and meta.get("exam") not in ("explicit", "inferred", "none", None):
                warnings.append(f"{rel}: unusual exam status {meta.get('exam')!r}")
    for p in files:
        rel = str(p.relative_to(vault))
        if p.stem not in incoming and p.parent.name not in ("00_课程总览", "00_总览"):
            warnings.append(f"{rel}: no incoming wikilink (orphan)")
    report = {"files": len(files), "errors": errors, "warnings": warnings[:100],
              "error_count": len(errors), "warning_count": len(warnings)}
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"files={len(files)} errors={len(errors)} warnings={len(warnings)}")
        for e in errors[:30]:
            print("ERROR", e)
        for w in warnings[:20]:
            print("WARN ", w)
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
