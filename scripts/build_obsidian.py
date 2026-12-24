#!/usr/bin/env python3
"""Build an Obsidian course knowledge base from synthesis + extraction JSON.

Safety model:
  - default writes into 99_待审核/drafts/ (draft mode)
  - --publish writes the real folders
  - existing notes are overwritten only when `managed: true` AND the current
    generated-body hash matches the stored `generated_sha256`
  - a `## 人工补充` section is always preserved verbatim
  - conflicts are copied to 99_待审核/冲突/ instead of overwritten
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

import pystache
import yaml

from ckw_utils import atomic_copy2, atomic_write_text, ensure_within
from transforms import apply_math_fields

TEMPLATES = Path(__file__).resolve().parent.parent / "templates"
BAD_CHARS = re.compile(r'[\\/:*?"<>|#^\[\]]')


def slug(text: str, fallback: str = "note") -> str:
    text = BAD_CHARS.sub(" ", text or "").strip()
    text = re.sub(r"\s+", " ", text)
    return text[:80] or fallback


def unique_name(name: str, used: set[str]) -> str:
    base = slug(name)
    candidate = base
    i = 2
    while candidate.lower() in used:
        candidate = f"{base} ({i})"
        i += 1
    used.add(candidate.lower())
    return candidate


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def split_frontmatter(text: str) -> tuple[dict, str]:
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---\n", 4)
    if end == -1:
        return {}, text
    meta = yaml.safe_load(text[4:end]) or {}
    return meta, text[end + 5:]


def split_manual(body: str) -> tuple[str, str]:
    marker = "\n## 人工补充"
    idx = body.find(marker)
    if idx == -1:
        return body, ""
    return body[:idx], body[idx:]


def render(template_name: str, context: dict) -> str:
    template = (TEMPLATES / template_name).read_text(encoding="utf-8")
    if template.startswith("---\n"):
        end = template.find("\n---\n", 4)
        if end != -1:
            template = template[end + 5:]
    return pystache.Renderer(escape=lambda s: s).render(template, context)


def yaml_list(values: list[str]) -> str:
    return "[" + ", ".join(json.dumps(v, ensure_ascii=False) for v in values) + "]"


def normalize_body(body: str) -> str:
    return re.sub(r"\n{3,}", "\n\n", body.strip())


def build_note(front: dict, body: str) -> str:
    body = normalize_body(body)
    fm = yaml.safe_dump(front, allow_unicode=True, sort_keys=False, default_flow_style=False).strip()
    return f"---\n{fm}\n---\n\n{body}\n"


class Writer:
    def __init__(self, vault: Path, draft: bool, force: bool, dry_run: bool):
        self.vault = vault
        self.draft = draft
        self.force = force
        self.dry_run = dry_run
        self.report = {"written": [], "updated": [], "conflicts": [], "skipped": [],
                       "manual_kept": [], "force_backups": []}

    def target(self, rel: Path) -> Path:
        base = self.vault / ("99_待审核/drafts" if self.draft else "")
        return ensure_within(base / rel, self.vault, "note target")

    def write(self, rel: Path, front: dict, body: str) -> None:
        path = self.target(rel)
        body = normalize_body(body)
        if front.get("managed"):
            front["generated_sha256"] = sha(body)
        full = build_note(front, body)
        rel_s = str(rel)
        if not path.exists():
            self.report["written"].append(rel_s)
        else:
            old = path.read_text(encoding="utf-8")
            meta, old_body = split_frontmatter(old)
            old_gen, manual = split_manual(old_body)
            if not meta.get("managed"):
                conflict = self.vault / "99_待审核/冲突" / rel
                if not self.dry_run:
                    conflict.parent.mkdir(parents=True, exist_ok=True)
                    atomic_write_text(conflict, full)
                self.report["conflicts"].append(rel_s)
                return
            stored = meta.get("generated_sha256")
            if stored and stored != sha(normalize_body(old_gen)):
                if not self.force:
                    conflict = self.vault / "99_待审核/冲突" / rel
                    if not self.dry_run:
                        conflict.parent.mkdir(parents=True, exist_ok=True)
                        atomic_write_text(conflict, full)
                    self.report["conflicts"].append(rel_s)
                    return
                backup = self.vault / "99_待审核/backups/force" / rel
                if not self.dry_run:
                    backup.parent.mkdir(parents=True, exist_ok=True)
                    atomic_write_text(backup, old)
                self.report["force_backups"].append(rel_s)
            if manual:
                body = body.rstrip() + "\n" + manual
                full = build_note(front, body)
                self.report["manual_kept"].append(rel_s)
            self.report["updated"].append(rel_s)
        if not self.dry_run:
            path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_text(path, full)


def fmt_pending(x) -> str:
    if isinstance(x, dict):
        item = x.get("item_id", "")
        reason = x.get("reason", "")
        return f"{item}：{reason}" if item else reason
    return str(x)


def note_front(kind: str, course: str, extra: dict) -> dict:
    front = {
        "type": kind,
        "course": course,
        "managed": True,
        "updated": __import__("datetime").date.today().isoformat(),
    }
    front.update(extra)
    return front


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--synthesis", required=True)
    ap.add_argument("--extractions", required=True, help="directory containing *.json extraction files")
    ap.add_argument("--vault", required=True)
    ap.add_argument("--slide-images", help="directory of rendered slide dirs (each with manifest.json)")
    ap.add_argument("--pages-dir", help="directory of pages/<slug>/pages_enriched.jsonl for visual filtering")
    ap.add_argument("--max-images", type=int, default=2, help="max source-page images per concept note")
    ap.add_argument("--draft", action="store_true", help="write to 99_待审核/drafts (default)")
    ap.add_argument("--publish", action="store_true", help="explicitly write the real folders")
    ap.add_argument("--force", action="store_true",
                    help="DANGEROUS: bypass generated_sha256 protection and overwrite managed notes (old versions backed up to 99_待审核/backups/force; confirm with user)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--render-config", help="YAML/JSON with render options (or course.yaml containing render:)")
    ap.add_argument("--report", help="write structured build report JSON to this path")
    args = ap.parse_args()
    if args.draft and args.publish:
        ap.error("--draft and --publish are mutually exclusive")
    publish_mode = bool(args.publish)
    if args.force:
        print("WARNING: --force bypasses generated_sha256 protection; old managed notes will be backed up under 99_待审核/backups/force.")

    syn = json.loads(Path(args.synthesis).read_text(encoding="utf-8"))
    course = syn.get("course", "课程")
    if BAD_CHARS.search(course or "") or (course or "").strip() in ("", ".", ".."):
        ap.error(f"course name contains unsafe path characters: {course!r}")
    course_slug = syn.get("course_slug") or re.sub(r"\s+", "-", course)
    if BAD_CHARS.search(course_slug or "") or "/" in course_slug or "\\" in course_slug:
        ap.error(f"course_slug contains unsafe path characters: {course_slug!r}")
    vault = Path(args.vault).expanduser().resolve()
    if vault == Path("/") or vault == Path.home().resolve():
        ap.error(f"refusing to write notes into unsafe vault path: {vault}")
    render_options: dict = {}
    if args.render_config:
        raw_rc = yaml.safe_load(Path(args.render_config).read_text(encoding="utf-8")) or {}
        if isinstance(raw_rc, dict):
            render_options = raw_rc.get("render", raw_rc) or {}
    writer = Writer(vault, not publish_mode, args.force, args.dry_run)
    math_changes = 0

    image_map: dict[str, Path] = {}
    if args.slide_images:
        for manifest in Path(args.slide_images).glob("*/manifest.json"):
            data = json.loads(manifest.read_text(encoding="utf-8"))
            image_map[data.get("source_file", manifest.parent.name)] = manifest.parent

    def img_path(src_dir: Path, page: int):
        for cand in (f"p{page:03d}.jpg", f"p{page}.jpg",
                     f"slide-{page:03d}.jpg", f"slide-{page:02d}.jpg", f"slide-{page}.jpg"):
            f = src_dir / cand
            if f.exists():
                return f
        return None

    page_meta: dict[str, dict[int, dict]] = {}
    if args.pages_dir:
        for manifest in Path(args.pages_dir).glob("*/manifest.json"):
            data = json.loads(manifest.read_text(encoding="utf-8"))
            source = data.get("source_file")
            if not source:
                continue
            pages_file = manifest.parent / "pages_enriched.jsonl"
            if not pages_file.exists():
                pages_file = manifest.parent / "pages.jsonl"
            if not pages_file.exists():
                continue
            page_meta[source] = {
                json.loads(line)["page_number"]: json.loads(line)
                for line in pages_file.read_text(encoding="utf-8").splitlines() if line.strip()
            }
            page_meta[Path(source).stem] = page_meta[source]

    VISUAL_WORDS = ("卡诺图", "波形", "电路图", "逻辑图", "状态图", "状态转移", "时序图",
                    "特性曲线", "示意图", "门电路", "逻辑门符号", "门符号", "毛刺", "尖峰", "画圈")
    FIGURE_RE = re.compile(r"图\s*\d+(?:\.\d+)?")

    def is_visual_page(rec: dict, concept_text: str = "") -> bool:
        if rec.get("picture_count", 0) > 0:
            return True
        text = (rec.get("title") or "") + " " + " ".join(b.get("text", "") for b in rec.get("blocks", []))
        if any(w in text for w in VISUAL_WORDS) or FIGURE_RE.search(text):
            return True
        return bool(concept_text and any(w in concept_text for w in VISUAL_WORDS))

    def visual_score(rec: dict, concept_text: str = "") -> int:
        text = (rec.get("title") or "") + " " + " ".join(b.get("text", "") for b in rec.get("blocks", []))
        score = 3 if rec.get("picture_count", 0) > 0 else 0
        if any(w in text for w in VISUAL_WORDS):
            score += 2
        if FIGURE_RE.search(text):
            score += 1
        if rec.get("char_count", 999) < 120:
            score += 1
        if concept_text and any(w in concept_text for w in VISUAL_WORDS):
            score += 1
        return score

    def asset_name(source_file: str, page: int) -> str:
        stem = re.sub(r'[\\/:*?"<>|#^\[\]\s]+', "_", Path(source_file).stem).strip("_")
        return f"{stem}_p{page:03d}.jpg"

    def copy_asset(src: Path, dest: Path) -> None:
        dest = ensure_within(dest, vault, "image asset")
        if not args.dry_run:
            dest.parent.mkdir(parents=True, exist_ok=True)
            if not dest.exists():
                atomic_copy2(src, dest)

    def source_images(sources: list[dict], concept_text: str = "", max_items: int = 3) -> list[dict]:
        entries, seen = [], set()
        for s in sources or []:
            file, page = s.get("file"), int(s.get("page", 0))
            if not file or not page or (file, page) in seen:
                continue
            seen.add((file, page))
            rec = page_meta.get(file) or page_meta.get(Path(file).stem)
            rec = rec.get(page) if rec else None
            if rec is not None and not is_visual_page(rec, concept_text):
                continue
            src_dir = image_map.get(file)
            if not src_dir:
                continue
            src = img_path(src_dir, page)
            if src is None:
                continue
            name = asset_name(file, page)
            entries.append({"file": file, "page": page, "image_name": name,
                            "score": visual_score(rec or {}, concept_text)})
        entries.sort(key=lambda e: (-e["score"], e["page"]))
        entries = entries[:max_items]
        for e in entries:
            e.pop("score", None)
            dest = vault / "07_课件图" / e["image_name"]
            copy_asset(img_path(image_map[e["file"]], e["page"]), dest)
        return entries

    def review_label(target: str) -> str:
        if target == "definition":
            return "基本概念"
        if target == "derivation":
            return "推导与证明"
        if target == "knowledge_supplement.summary":
            return "知识补充摘要"
        m = re.match(r"^knowledge_supplement\.(notes|formulas)\[(\d+)\]$", target or "")
        if m:
            base = "知识补充说明" if m.group(1) == "notes" else "知识补充公式"
            return f"{base} {int(m.group(2)) + 1}"
        m = re.match(r"^(\w+)\[(\d+)\]$", target or "")
        if m:
            labels = {"key_points": "核心要点", "formulas": "公式", "conditions": "适用条件",
                      "properties": "典型性质", "sources": "原始来源", "examples": "例题"}
            return f"{labels.get(m.group(1), m.group(1))} {int(m.group(2)) + 1}"
        return target or "待核对段落"

    def review_image(file_hint: str | None, pages: list[int], concept_sources: list[dict]):
        for pg in pages:
            candidates = [file_hint] if file_hint else []
            for s in concept_sources:
                if int(s.get("page", 0)) == pg and s.get("file") not in candidates:
                    candidates.append(s.get("file"))
            for file in candidates:
                if not file or file not in image_map:
                    continue
                src = img_path(image_map[file], pg)
                if src and src.exists():
                    name = asset_name(file, pg)
                    dest = vault / "07_课件图" / name
                    copy_asset(src, dest)
                    return {"file": file, "page": pg, "image_name": name}
        return None

    def render_review_block(target: str, content: str, rb_index: dict, concept: dict, used_ids: set) -> str:
        rbs = rb_index.get(target) or []
        if not rbs or not content.strip():
            return content
        for rb in rbs:
            if rb.get("id"):
                used_ids.add(rb["id"])
        sev = (rbs[0].get("severity") or "warning").lower()
        callout = {"info": "question", "question": "question", "error": "danger", "danger": "danger"}.get(sev, "warning")
        pages: list[int] = []
        for rb in rbs:
            for p in rb.get("pages") or ([rb.get("page")] if rb.get("page") else []):
                try:
                    pages.append(int(p))
                except (TypeError, ValueError):
                    pass
        pages = sorted(set(pages))
        file_hint = next((rb.get("file") for rb in rbs if rb.get("file")), None)
        header = f"> [!{callout}] 待核对" + (f" · 第 {'、'.join(map(str, pages))} 页" if pages else "")
        lines = [header]
        seen_reasons = set()
        for rb in rbs:
            reason = (rb.get("reason") or "").strip()
            if not reason or reason in seen_reasons:
                continue
            seen_reasons.add(reason)
            lines.append(f"> **原因**：{reason}")
        img = review_image(file_hint, pages, concept.get("sources", [])) if pages else None
        if img:
            lines.append(f"> 原页图：![[{img['image_name']}|520]]")
        if len(lines) > 1:
            lines.append(">")
        for line in content.splitlines():
            lines.append("> " + line if line.strip() else ">")
        anchor = rbs[0].get("id")
        if anchor:
            lines.append(f"^{anchor}")
        return "\n".join(lines)

    def assemble_parts(parts: list[str]) -> str:
        out: list[str] = []
        prev_callout = False
        for part in parts:
            is_callout = part.startswith("> [!")
            if out and (is_callout or prev_callout):
                out.append("")
            out.append(part)
            prev_callout = is_callout
        return "\n".join(out)

    def render_list(field: str, items: list[str], rb_index: dict, concept: dict, used_ids: set) -> str | None:
        if not items:
            return None
        parts = []
        for i, item in enumerate(items):
            md = f"- {item}"
            md = render_review_block(f"{field}[{i}]", md, rb_index, concept, used_ids)
            parts.append(md)
        return assemble_parts(parts)

    def render_formula_main(f: dict) -> str:
        lines = ["$$", f.get("latex", "") or f.get("plain", ""), "$$"]
        if f.get("plain"):
            lines += ["", f"- 原始写法：`{f['plain']}`"]
        if f.get("condition"):
            lines += [f"- 适用条件：{f['condition']}"]
        return "\n".join(lines)

    def render_formula_supplement(f: dict) -> str:
        lines = ["$$", f.get("latex", "") or f.get("plain", ""), "$$"]
        if f.get("note"):
            lines += ["", f"- 说明：{f['note']}"]
        return "\n".join(lines)

    extractions = []
    for p in sorted(Path(args.extractions).glob("*.json")):
        data = json.loads(p.read_text(encoding="utf-8"))
        if "pages" in data and "source_file" in data:
            extractions.append(data)
    deck_by_file = {e["source_file"]: e for e in extractions}

    # concept id -> note name
    used: set[str] = set()
    concept_name: dict[str, str] = {}
    for c in syn["concepts"]:
        concept_name[c["id"]] = unique_name(c["name"], used)
    item_to_concept: dict[str, str] = {}
    for c in syn["concepts"]:
        for item_id in c.get("source_item_ids", []):
            item_to_concept[item_id] = c["id"]
    name_to_note: dict[str, str] = {}
    for c in syn["concepts"]:
        name_to_note[c["name"]] = concept_name[c["id"]]
        for alias in c.get("aliases", []):
            name_to_note.setdefault(alias, concept_name[c["id"]])

    def rel_link(name: str) -> str:
        note = name_to_note.get(name)
        return f"[[{note}]]" if note else name

    # Precompute example note names so concept notes can link them.
    used_examples: set[str] = set()
    example_notes = []
    example_links_by_concept: dict[str, list[str]] = {}
    for c in syn["concepts"]:
        for ex in c.get("examples", []) or []:
            title = ex.get("title") or f"{c['name']} 例题"
            ename = unique_name(title, used_examples)
            example_notes.append((c, ex, ename))
            example_links_by_concept.setdefault(c["id"], []).append(f"[[{ename}]]")
    for ex in syn.get("examples", []) or []:
        title = ex.get("title") or "例题"
        ename = unique_name(title, used_examples)
        related_ids = ex.get("related_concept_ids", [])
        pseudo = {"id": None, "name": "、".join(concept_name[x] for x in related_ids if x in concept_name) or "（未关联）",
                  "sources": ex.get("sources", [])}
        example_notes.append((pseudo, ex, ename))
        for rid in related_ids:
            if rid in concept_name:
                example_links_by_concept.setdefault(rid, []).append(f"[[{ename}]]")

    # ---------- concept notes ----------
    for c in syn["concepts"]:
        cr, changed_here = apply_math_fields(c, render_options)
        math_changes += changed_here
        name = concept_name[c["id"]]
        review_blocks = c.get("review_blocks", []) or []
        for i, rb in enumerate(review_blocks):
            rb.setdefault("id", f"rb{i + 1}")
        rb_index: dict[str, list[dict]] = {}
        for rb in review_blocks:
            if rb.get("target"):
                rb_index.setdefault(rb["target"], []).append(rb)
        used_rb_ids: set[str] = set()

        definition_md = cr.get("definition", "")
        if definition_md:
            definition_md = render_review_block("definition", definition_md, rb_index, c, used_rb_ids)
        key_points_md = render_list("key_points", cr.get("key_points", []) or [], rb_index, c, used_rb_ids)
        formula_parts = []
        for i, f in enumerate(cr.get("formulas", []) or []):
            md = render_formula_main(f)
            md = render_review_block(f"formulas[{i}]", md, rb_index, c, used_rb_ids)
            formula_parts.append(md)
        formulas_md = "\n\n".join(formula_parts) if formula_parts else None
        conditions_md = render_list("conditions", cr.get("conditions", []) or [], rb_index, c, used_rb_ids)
        derivation_md = cr.get("derivation", "")
        if derivation_md:
            derivation_md = render_review_block("derivation", derivation_md, rb_index, c, used_rb_ids)
        properties_md = render_list("properties", cr.get("properties", []) or [], rb_index, c, used_rb_ids)
        exam = c.get("exam") or {}
        status = exam.get("status", "none")
        exam_ctx = None
        concept_text = " ".join([c.get("name", ""), c.get("definition", ""),
                                 " ".join(c.get("key_points", [])),
                                 " ".join(c.get("review_reasons", []))])
        src_imgs = source_images(c.get("sources", []), concept_text, max_items=args.max_images)
        ex_figs = []
        for fig in c.get("example_page_images", []) or []:
            file, page = fig.get("file"), int(fig.get("page", 0))
            src_dir = image_map.get(file)
            src = img_path(src_dir, page) if src_dir else None
            if src and src.exists():
                img_name = asset_name(file, page)
                dest = vault / "07_课件图" / img_name
                copy_asset(src, dest)
                ex_figs.append({"file": file, "page": page, "image_name": img_name})
        if status in ("explicit", "inferred"):
            exam_ctx = {
                "status_label": "教师明确考点" if status == "explicit" else "推测重点（非明确考点）",
                "evidence": "；".join(exam.get("evidence", [])) or "（无原文依据）",
                "pitfalls": exam.get("pitfalls", []),
            }
        scope = exam.get("scope")
        scope_ctx = None
        if scope in ("required", "optional", "excluded"):
            scope_ctx = {
                "label": exam.get("scope_label") or {"required": "本次考试范围（必考）",
                          "optional": "可选内容（不考试）",
                          "excluded": "本次考试范围外（教师划掉）"}[scope],
                "evidence": "；".join(exam.get("scope_evidence", [])) or "教师考点清单",
            }
        ks = cr.get("knowledge_supplement")
        ks_ctx = None
        if ks and (ks.get("summary") or ks.get("notes") or ks.get("formulas")):
            summary_md = ks.get("summary", "") or ""
            if summary_md:
                summary_md = render_review_block("knowledge_supplement.summary", summary_md, rb_index, c, used_rb_ids)
            ks_notes = []
            for i, note in enumerate(ks.get("notes", []) or []):
                md = render_review_block(f"knowledge_supplement.notes[{i}]", f"- {note}", rb_index, c, used_rb_ids)
                ks_notes.append(md)
            ks_formulas = []
            for i, f in enumerate(ks.get("formulas", []) or []):
                md = render_formula_supplement(f)
                md = render_review_block(f"knowledge_supplement.formulas[{i}]", md, rb_index, c, used_rb_ids)
                ks_formulas.append(md)
            ks_ctx = {
                "summary": summary_md,
                "notes_markdown": assemble_parts(ks_notes) if ks_notes else None,
                "formulas_markdown": "\n\n".join(ks_formulas) if ks_formulas else None,
            }
        source_parts = []
        sources = c.get("sources", []) or []
        for i, s in enumerate(sources):
            md = f"- {s.get('file', '')}：第 {s.get('page', '')} 页"
            md = render_review_block(f"sources[{i}]", md, rb_index, c, used_rb_ids)
            source_parts.append(md)
        sources_md = assemble_parts(source_parts) if source_parts else None

        banner_items = []
        for rb in review_blocks:
            banner_items.append({
                "id": rb.get("id"),
                "label": review_label(rb.get("target", "")),
                "reason": (rb.get("reason") or "").strip(),
            })
        remaining_parts = []
        for rb in review_blocks:
            if rb.get("id") in used_rb_ids:
                continue
            remaining_parts.append(f"- {(rb.get('reason') or '').strip()} ^{rb.get('id')}")
        if not review_blocks and c.get("needs_review"):
            for i, reason in enumerate(c.get("review_reasons", []) or []):
                rid = f"review-{i + 1}"
                banner_items.append({"id": rid, "label": "待人工确认", "reason": reason})
                remaining_parts.append(f"- {reason} ^{rid}")
        review_banner = {"count": len(banner_items), "items": banner_items} if banner_items else None
        review_markdown = "\n".join(remaining_parts) if remaining_parts else None

        ctx = {
            "course": course, "course_slug": course_slug, "name": name,
            "type": c.get("type", "CORE"), "type_slug": c.get("type", "CORE").lower(),
            "aliases_yaml": yaml_list(c.get("aliases", [])),
            "exam_status": status, "confidence": c.get("confidence", "medium"),
            "needs_review": str(bool(c.get("needs_review"))).lower(),
            "review_banner": review_banner,
            "definition": definition_md or None,
            "key_points_markdown": key_points_md,
            "formulas_markdown": formulas_md,
            "knowledge_supplement": ks_ctx,
            "conditions_markdown": conditions_md,
            "derivation": derivation_md or None,
            "properties_markdown": properties_md,
            "examples": c.get("examples", []),
            "examples_block": ({"items": c.get("examples", [])} if c.get("examples") else None),
            "example_links": example_links_by_concept.get(c["id"], []),
            "example_links_block": ({"items": example_links_by_concept.get(c["id"], [])}
                                    if example_links_by_concept.get(c["id"]) else None),
            "exam": exam_ctx,
            "scope": scope_ctx,
            "prerequisites": [rel_link(x) for x in c.get("prerequisites", [])],
            "followups": [rel_link(x) for x in c.get("followups", [])],
            "related": [rel_link(x) for x in c.get("related", [])],
            "sources": sources,
            "sources_markdown": sources_md,
            "source_images_block": ({"items": src_imgs} if src_imgs else None),
            "example_figures_block": ({"items": ex_figs} if ex_figs else None),
            "review_markdown": review_markdown,
        }
        body = render("concept-note.md", ctx)
        front = note_front("concept", course, {
            "concept_type": c.get("type", "CORE"), "aliases": c.get("aliases", []),
            "exam": status, "confidence": c.get("confidence", "medium"),
            "needs_review": bool(c.get("needs_review")), "tags": [f"course/{course_slug}"],
            "generated_sha256": sha(body),
        })
        writer.write(Path("02_知识点") / f"{name}.md", front, body)

    # ---------- example notes ----------
    for c, ex, ename in example_notes:
        lines = [f"# {ename}", "", "## 题目", "", ex.get("problem", "") or "（题目文本缺失，见原始课件）", ""]
        if ex.get("steps"):
            lines += ["## 求解过程", ""] + [f"{i}. {s}" for i, s in enumerate(ex["steps"], 1)] + [""]
        if ex.get("answer"):
            lines += ["## 答案", "", ex["answer"], ""]
        related_links = []
        if c.get("id") and c["id"] in concept_name:
            related_links.append(f"[[{concept_name[c['id']]}]]")
        for rid in ex.get("related_concept_ids", []):
            if rid in concept_name and concept_name[rid] not in related_links:
                related_links.append(f"[[{concept_name[rid]}]]")
        if related_links:
            lines += ["## 关联知识点", ""] + [f"- {x}" for x in related_links] + [""]
        sources = ex.get("sources") or c.get("sources", [])
        if sources:
            lines += ["## 原始来源", ""] + [f"- {s['file']}：第 {s['page']} 页" for s in sources] + [""]
        ex_figs = ex.get("figures") or []
        if ex_figs:
            ex_imgs = []
            for fig in ex_figs:
                file, page = fig.get("file"), int(fig.get("page", 0))
                src_dir = image_map.get(file)
                src = img_path(src_dir, page) if src_dir else None
                if src and src.exists():
                    name = asset_name(file, page)
                    dest = vault / "07_课件图" / name
                    copy_asset(src, dest)
                    ex_imgs.append({"file": file, "page": page, "image_name": name})
        else:
            ex_imgs = source_images(sources, " ".join([ex.get("title", ""), ex.get("problem", ""),
                                                        " ".join(ex.get("steps", []) or [])]), max_items=1)
        if ex_imgs:
            lines += ["## 原始课件图", ""]
            for im in ex_imgs:
                lines += [f"### {im['file']} · 第 {im['page']} 页", "",
                          f"![[{im['image_name']}|640]]", ""]
        body = "\n".join(lines)
        front = note_front("example", course, {
            "related_concept": c.get("name", ""), "tags": [f"course/{course_slug}", "example"],
            "generated_sha256": sha(body),
        })
        writer.write(Path("04_例题案例") / f"{ename}.md", front, body)

    # ---------- lecture indexes ----------
    deck_links = []
    for e in extractions:
        chapter = e.get("chapter") or e["source_file"]
        chapter = re.sub(r"（第(\d+)部分：.*?）", r"（第\1部分）", chapter)
        pages_ctx = []
        issues = []
        items_ctx = []
        seen_items = set()
        for p in e["pages"]:
            conf = p.get("extraction_confidence", "medium")
            review = any(i.get("needs_review") for i in p["knowledge_items"]) or bool(p.get("unresolved_issues"))
            if p.get("unresolved_issues"):
                issues += [{"page": p["page_number"], "issue": x} for x in p["unresolved_issues"]]
            pages_ctx.append({
                "page_number": p["page_number"], "title": p.get("title") or "（无标题）",
                "page_type": p.get("page_type", "OTHER"), "item_count": len(p["knowledge_items"]),
                "formula_count": len(p.get("formulas", [])), "picture_count": sum(1 for b in p.get("content", []) if "图片" in b) if isinstance(p.get("content"), list) else 0,
                "confidence": conf, "review": "是" if review else "",
            })
            for item in p["knowledge_items"]:
                cid = item_to_concept.get(item["id"])
                if cid and cid not in seen_items:
                    seen_items.add(cid)
                    items_ctx.append({"type_label": item["type"], "note_name": concept_name[cid], "page": p["page_number"]})
        coverage = round(100 * e.get("parsed_page_count", 0) / max(1, e.get("page_count", 1)), 1)
        body = render("lecture-note.md", {
            "course": course, "course_slug": course_slug, "chapter": chapter,
            "source_file": e["source_file"], "source_type": e.get("source_type", "pptx"),
            "page_count": e.get("page_count", 0), "parsed_page_count": e.get("parsed_page_count", 0),
            "coverage": coverage, "docling_version": syn.get("docling_version", "2.156.0"),
            "pages": pages_ctx, "items": items_ctx, "examples": [], "issues": issues[:30],
        })
        front = note_front("lecture-index", course, {
            "chapter": chapter, "source_file": e["source_file"], "source_type": e.get("source_type", "pptx"),
            "page_count": e.get("page_count", 0), "tags": [f"course/{course_slug}", "lecture"],
            "generated_sha256": sha(body),
        })
        fname = unique_name(chapter, used)
        writer.write(Path("01_原始课件索引") / f"{fname}.md", front, body)
        deck_links.append({"link": f"[[{fname}]]", "chapter": chapter})

    # ---------- exam index ----------
    exp, inf = [], []
    for c in syn["concepts"]:
        exam = c.get("exam") or {}
        status = exam.get("status", "none")
        if status not in ("explicit", "inferred"):
            continue
        row = {
            "note_name": concept_name[c["id"]], "type": c.get("type", "CORE"),
            "source": "、".join(f"{s['file']} p{s['page']}" for s in c.get("sources", [])[:3]),
            "evidence": "；".join(exam.get("evidence", [])),
        }
        (exp if status == "explicit" else inf).append(row)
    scope_req, scope_opt, scope_exc = [], [], []
    for c in syn["concepts"]:
        exam = c.get("exam") or {}
        sc = exam.get("scope")
        if sc not in ("required", "optional", "excluded"):
            continue
        row = {
            "note_name": concept_name[c["id"]], "type": c.get("type", "CORE"),
            "evidence": "；".join(exam.get("scope_evidence", [])) or "教师考点清单",
        }
        (scope_req if sc == "required" else scope_opt if sc == "optional" else scope_exc).append(row)
    body = render("exam-index.md", {
        "course": course, "course_slug": course_slug,
        "explicit": exp, "inferred": inf,
        "explicit_count": len(exp), "inferred_count": len(inf),
        "scope_required": scope_req, "scope_optional": scope_opt, "scope_excluded": scope_exc,
        "scope_required_count": len(scope_req), "scope_optional_count": len(scope_opt),
        "scope_excluded_count": len(scope_exc),
        "pending_count": len(syn.get("pending_review", [])),
        "has_scope": bool(scope_req or scope_opt or scope_exc),
        "scope_section_title": syn.get("scope_section_title", "教师考点清单（2026-12-10）"),
        "scope_note": syn.get("scope_note", "教师考点清单（2026-12-10）"),
        "scope_description": syn.get("scope_description", "按教师提供的考试范围标注必考、可选与不考。"),
        "scope_required_label": syn.get("scope_required_label", "必考范围"),
        "scope_optional_label": syn.get("scope_optional_label", "可选内容（不考试"),
        "scope_excluded_label": syn.get("scope_excluded_label", "教师划掉 / 不考"),
        "scope_required_stat": syn.get("scope_required_stat", "考试范围必考"),
        "scope_optional_stat": syn.get("scope_optional_stat", "可选内容（不考试）"),
        "scope_excluded_stat": syn.get("scope_excluded_stat", "教师划掉/不考"),
    })
    front = note_front("exam-index", course, {"tags": [f"course/{course_slug}", "exam"], "generated_sha256": sha(body)})
    writer.write(Path("03_考点索引") / f"{course}-考点清单.md", front, body)

    # ---------- processing report ----------
    decks_ctx = []
    failures = list(syn.get("failures", []))
    failures += [
        "课件中的图片与图示未做 OCR；图片公式、结构图、示意图需人工核对原页。",
        "文本解析在公式上下标、代码缩进与表格处可能错位，需结合页图核对。",
        "教师明确考点为 0 时，清单中的“推测重点”不得被当作明确考点。",
    ]
    for e in extractions:
        low = sum(1 for p in e["pages"] if len("".join(p.get("content", []))) < 15)
        empty = sum(1 for p in e["pages"] if p.get("page_type") == "BLANK")
        decks_ctx.append({
            "file": e["source_file"], "page_count": e.get("page_count", 0),
            "parsed_page_count": e.get("parsed_page_count", 0),
            "coverage": round(100 * e.get("parsed_page_count", 0) / max(1, e.get("page_count", 1)), 1),
            "empty_count": empty, "low_text_count": low,
        })
    item_count = sum(len(p["knowledge_items"]) for e in extractions for p in e["pages"])
    review_count = sum(1 for e in extractions for p in e["pages"] for i in p["knowledge_items"] if i.get("needs_review"))
    type_counts: dict[str, int] = {}
    for e in extractions:
        for p in e["pages"]:
            for i in p["knowledge_items"]:
                type_counts[i["type"]] = type_counts.get(i["type"], 0) + 1
    body = render("processing-report.md", {
        "course": course, "course_slug": course_slug, "decks": decks_ctx,
        "item_count": item_count, "type_counts": " / ".join(f"{k}:{v}" for k, v in sorted(type_counts.items())),
        "review_count": review_count,
        "no_item_pages": sum(1 for e in extractions for p in e["pages"] if not p["knowledge_items"]),
        "formula_count": sum(len(p.get("formulas", [])) for e in extractions for p in e["pages"]),
        "formula_review_count": sum(1 for e in extractions for p in e["pages"] for f in p.get("formulas", []) if isinstance(f, dict) and f.get("needs_review")),
        "picture_pages": "见各课件索引与原始 JSON（提取文本不含图片内容）",
        "asset_issues": "见 06_处理记录/原始解析 manifest",
        "missing_source": 0, "broken_links": "见 audit_links.py 输出", "orphans": "见 audit_links.py 输出",
        "failures": failures,
    })
    front = note_front("processing-report", course, {"tags": [f"course/{course_slug}", "quality"], "generated_sha256": sha(body)})
    writer.write(Path("06_处理记录") / f"{course}-处理质量报告.md", front, body)

    # ---------- MOC ----------
    chapters_ctx = []
    for ch in syn.get("chapters", []):
        cids = ch.get("concept_ids", [])
        ch_exam = []
        for cid in cids:
            c = next((x for x in syn["concepts"] if x["id"] == cid), None)
            if c and (c.get("exam") or {}).get("status") in ("explicit", "inferred"):
                ch_exam.append(f"[[{concept_name[cid]}]]")
        chapters_ctx.append({
            "name": ch.get("name", ""),
            "deck_links": "、".join(d["link"] for d in deck_links if d["chapter"] in ch.get("deck_chapters", [ch.get("name")])) or "—",
            "concept_links": "、".join(f"[[{concept_name[cid]}]]" for cid in cids[:40] if cid in concept_name) or "—",
            "exam_links": "、".join(ch_exam) or "—",
        })
    groups: dict[str, list[str]] = {}
    for c in syn["concepts"]:
        groups.setdefault(c.get("type", "OTHER"), []).append(f"[[{concept_name[c['id']]}]]")
    concept_groups = [{"group_name": k, "concept_links": "、".join(v)} for k, v in sorted(groups.items())]
    exam_links = [{"link": f"[[{concept_name[c['id']]}]]", "status_label": "明确考点" if (c.get("exam") or {}).get("status") == "explicit" else "推测重点"}
                  for c in syn["concepts"] if (c.get("exam") or {}).get("status") in ("explicit", "inferred")]
    pending = [f"[[{concept_name[c['id']]}]]：{'；'.join(c.get('review_reasons', [])) or '待审核'}"
               for c in syn["concepts"] if c.get("needs_review")] + [fmt_pending(x) for x in syn.get("pending_review", [])]
    body = render("course-moc.md", {
        "course": course, "course_slug": course_slug,
        "deck_count": len(extractions), "page_count": sum(e.get("page_count", 0) for e in extractions),
        "concept_count": len(syn["concepts"]), "explicit_exam_count": len(exp),
        "inferred_exam_count": len(inf), "pending_count": len(pending),
        "chapters": chapters_ctx, "concept_groups": concept_groups,
        "exam_links": exam_links[:40], "deck_links": deck_links, "pending": pending[:40],
    })
    front = note_front("course-moc", course, {"tags": [f"course/{course_slug}", "moc"], "generated_sha256": sha(body)})
    writer.write(Path("00_课程总览") / f"{course}-MOC.md", front, body)

    # ---------- knowledge graph guide (Obsidian native view) ----------
    rel_label = {"part_of": "属于", "prerequisite_of": "前置", "derived_from": "推导自",
                 "related_to": "相关", "contradicts": "冲突", "applied_in": "应用于"}
    rel_rows = []
    for rel in syn.get("relations", []) or []:
        a = concept_name.get(rel.get("from"))
        b = concept_name.get(rel.get("to"))
        if a and b:
            rel_rows.append({"from_": a, "to_": b,
                             "label": rel_label.get(rel.get("type"), rel.get("type", "相关"))})
    graph_body = render("knowledge-graph.md", {
        "course": course, "course_slug": course_slug, "relations": rel_rows,
    })
    graph_front = note_front("graph-guide", course, {
        "tags": [f"course/{course_slug}", "graph"], "generated_sha256": sha(graph_body),
    })
    writer.write(Path("05_知识图谱") / f"{course}-知识图谱.md", graph_front, graph_body)

    # ---------- pending review ----------
    lines = [f"# {course} · 待审核清单", "", f"更新：{__import__('datetime').date.today().isoformat()}", ""]
    lines += ["> 审核方式见本课程《处理质量报告》；处理与冲突记录见 06_处理记录。", "", "## 待人工确认的知识点", ""]
    for c in syn["concepts"]:
        if not c.get("needs_review"):
            continue
        note = concept_name[c["id"]]
        rbs = c.get("review_blocks") or []
        if rbs:
            for rb in rbs:
                rid = rb.get("id") or "rb1"
                label = review_label(rb.get("target", ""))
                lines.append(f"- [[{note}#^{rid}|{note} · {label}]]：{rb.get('reason', '')}")
        else:
            lines.append(f"- [[{note}]]：{'；'.join(c.get('review_reasons', [])) or '需人工确认'}")
    lines += ["", "## 其他待审核项", ""] + [f"- {fmt_pending(x)}" for x in syn.get("pending_review", [])]
    writer.write(Path("99_待审核") / f"{course}-待审核清单.md", note_front("review-list", course, {"tags": [f"course/{course_slug}", "review"], "generated_sha256": sha("\n".join(lines))}), "\n".join(lines))

    # ---------- link audit ----------
    broken = []
    all_names = {x.name for x in vault.rglob("*") if x.is_file()}
    all_stems = {x.stem for x in vault.rglob("*.md")}
    for p in vault.rglob("*.md"):
        if "99_待审核/backups" in str(p):
            continue
        text = p.read_text(encoding="utf-8")
        for link in re.findall(r"\[\[([^\]|#]+)", text):
            target = link.strip()
            if target.endswith(".md"):
                target = target[:-3]
            if target not in all_stems and target not in all_names:
                broken.append(f"{p.relative_to(vault)} -> {target}")
    writer.report["broken_links"] = broken[:50]
    writer.report["math_transformed"] = math_changes
    writer.report["force_used"] = bool(args.force)

    out = Path(args.report) if args.report else Path(args.synthesis).with_name("build-report.json")
    if not args.dry_run:
        atomic_write_text(out, json.dumps(writer.report, ensure_ascii=False, indent=2))
    print(json.dumps({k: len(v) if isinstance(v, list) else v for k, v in writer.report.items()}, ensure_ascii=False))
    if broken:
        print(f"WARNING: {len(broken)} broken wikilinks")
        for b in broken[:10]:
            print(" -", b)


if __name__ == "__main__":
    main()
