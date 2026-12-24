#!/usr/bin/env python3
"""Course workspace manager for course-knowledge-curator.

One CLI for the deterministic parts of the pipeline:
  init -> ingest -> slides -> (agent: extract/synthesize) -> publish -> audit

The agent owns EXTRACT and SYNTHESIZE (LLM work). Everything else is
idempotent, path-safe and JSON-reportable so an agent can drive it.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
from collections import Counter
from pathlib import Path

import yaml

from ckw_utils import (atomic_copy2, atomic_write_text, ensure_within, has_module,
                       is_macos, is_windows, python_supported, resolve_executable)
from transforms import TRANSFORMS

HERE = Path(__file__).resolve().parent
SKILL_DIR = HERE.parent
DEFAULT_KB = "课程知识库"
SOURCE_EXTS = {".pptx", ".pdf", ".docx"}
STATUS_LABELS = {
    "empty": "待导入",
    "ingested": "已解析",
    "extracted": "已提取",
    "synthesized": "已整合",
    "published": "已发布",
    "partial": "部分完成",
    "stale": "需更新",
    "archived": "已归档",
}


def today() -> str:
    return _dt.datetime.now().strftime("%Y-%m-%d")


def stamp() -> str:
    return _dt.datetime.now().strftime("%Y%m%d-%H%M%S")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def emit(data: dict, as_json: bool) -> None:
    if as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2, default=str))
        return
    for key, value in data.items():
        if isinstance(value, list):
            print(f"{key}:")
            for item in value:
                print(f"  - {item}")
        elif isinstance(value, dict):
            print(f"{key}: {json.dumps(value, ensure_ascii=False)}")
        else:
            print(f"{key}: {value}")


def fail(message: str, as_json: bool, code: int = 1) -> None:
    emit({"ok": False, "error": message}, as_json)
    raise SystemExit(code)


class ConfigError(ValueError):
    """Invalid or unsafe registry.yaml / course.yaml configuration."""


def _require_str(value, label: str, path: Path, allow_empty: bool = False) -> str:
    if not isinstance(value, str) or (not allow_empty and not value.strip()):
        raise ConfigError(f"{path}: {label} must be a non-empty string")
    if "\x00" in value:
        raise ConfigError(f"{path}: {label} contains NUL byte")
    return value


def load_config_yaml(path: Path, default, label: str):
    if not path.exists():
        return default
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigError(f"{path}: invalid YAML ({exc})") from exc
    except OSError as exc:
        raise ConfigError(f"{path}: cannot read config ({exc})") from exc
    if data is None:
        return default
    if not isinstance(data, dict):
        raise ConfigError(f"{path}: {label} must be a mapping/dict")
    return data


def _check_unknown_keys(data: dict, allowed: set[str], path: Path) -> None:
    unknown = sorted(set(data) - allowed)
    if unknown:
        raise ConfigError(f"{path}: unknown field(s): {', '.join(unknown)}")


def validate_registry_config(reg: dict, path: Path) -> None:
    _check_unknown_keys(reg, {"version", "knowledge_base", "vault_target", "defaults", "courses"}, path)
    if "version" in reg and not isinstance(reg["version"], (int, str)):
        raise ConfigError(f"{path}: version must be string or integer")
    if "knowledge_base" in reg:
        _require_str(reg["knowledge_base"], "knowledge_base", path)
    if "vault_target" in reg:
        _require_str(reg["vault_target"], "vault_target", path, allow_empty=True)
    if "defaults" in reg and not isinstance(reg["defaults"], dict):
        raise ConfigError(f"{path}: defaults must be a mapping/dict")
    courses = reg.get("courses", [])
    if not isinstance(courses, list):
        raise ConfigError(f"{path}: courses must be a list")
    allowed_entry = {"id", "name", "term", "source_dir", "work_dir", "vault_dir",
                     "status", "notes", "last_run"}
    for i, entry in enumerate(courses):
        if not isinstance(entry, dict):
            raise ConfigError(f"{path}: courses[{i}] must be a mapping/dict")
        _check_unknown_keys(entry, allowed_entry, path)
        cid = entry.get("id")
        if not isinstance(cid, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,63}", cid):
            raise ConfigError(f"{path}: courses[{i}].id is invalid: {cid!r}")
        for key in ("name", "term", "source_dir", "work_dir", "vault_dir", "status"):
            if key in entry and entry[key] is not None and not isinstance(entry[key], str):
                raise ConfigError(f"{path}: courses[{i}].{key} must be a string or null")
        if "last_run" in entry and entry["last_run"] is not None and not isinstance(entry["last_run"], (str, _dt.date, _dt.datetime)):
            raise ConfigError(f"{path}: courses[{i}].last_run must be a date/string or null")
        if "notes" in entry and not isinstance(entry["notes"], (int, float)):
            raise ConfigError(f"{path}: courses[{i}].notes must be numeric")


def validate_course_config(course: dict, path: Path) -> None:
    allowed = {"id", "name", "term", "created", "last_run", "status", "source_dir",
               "work_dir", "vault_dir", "slug_map", "stats", "batches", "render", "paths"}
    _check_unknown_keys(course, allowed, path)
    cid = course.get("id")
    if not isinstance(cid, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,63}", cid):
        raise ConfigError(f"{path}: id is invalid: {cid!r}")
    name = course.get("name")
    if not isinstance(name, str) or not name.strip() or name.strip() in (".", "..") or re.search(r'[\\/:*?"<>|#^\[\]\x00-\x1f]', name):
        raise ConfigError(f"{path}: name contains unsafe path characters")
    for key in ("term", "status", "source_dir", "work_dir", "vault_dir", "slug_map"):
        if key in course and course[key] is not None:
            _require_str(course[key], key, path, allow_empty=(key == "term"))
    for key in ("created", "last_run"):
        if key in course and course[key] is not None and not isinstance(course[key], (str, _dt.date, _dt.datetime)):
            raise ConfigError(f"{path}: {key} must be a date/string or null")
    if "stats" in course and not isinstance(course["stats"], dict):
        raise ConfigError(f"{path}: stats must be a mapping/dict")
    if "batches" in course:
        if not isinstance(course["batches"], list):
            raise ConfigError(f"{path}: batches must be a list")
        for i, batch in enumerate(course["batches"]):
            if not isinstance(batch, dict):
                raise ConfigError(f"{path}: batches[{i}] must be a mapping/dict")
            if "files" in batch and not isinstance(batch["files"], list):
                raise ConfigError(f"{path}: batches[{i}].files must be a list")
    if "paths" in course and not isinstance(course["paths"], dict):
        raise ConfigError(f"{path}: paths must be a mapping/dict")
    if "render" in course:
        render = course["render"]
        if not isinstance(render, dict):
            raise ConfigError(f"{path}: render must be a mapping/dict")
        _check_unknown_keys(render, {"key_points_math", "math_fields"}, path)
        if "key_points_math" in render and render["key_points_math"] not in ("plain", "latex"):
            raise ConfigError(f"{path}: render.key_points_math must be 'plain' or 'latex'")
        if "math_fields" in render:
            mf = render["math_fields"]
            if not isinstance(mf, list) or not all(isinstance(x, str) for x in mf):
                raise ConfigError(f"{path}: render.math_fields must be a list of strings")
            allowed_fields = {"definition", "key_points", "conditions", "properties"}
            bad = sorted(set(mf) - allowed_fields)
            if bad:
                raise ConfigError(f"{path}: render.math_fields has unknown field(s): {', '.join(bad)}")


def workspace_status(ws: Path, reg: dict | None = None) -> dict:
    entries: list[str] = []
    if ws.exists() and ws.is_dir():
        try:
            entries = sorted(p.name for p in ws.iterdir() if p.name != ".DS_Store")
        except OSError:
            entries = []
    registry_exists = (ws / "registry.yaml").exists()
    data = {
        "path": str(ws),
        "initialized": registry_exists,
        "registry_exists": registry_exists,
        "is_git_repo": (ws / ".git").exists(),
        "non_empty": bool(entries),
        "top_level_entries": entries[:12],
    }
    if reg is not None:
        data["course_count"] = len(reg.get("courses", []) or [])
    return data


def init_reminder(ws: Path) -> str:
    return (
        "Workspace is not initialized (no registry.yaml). If this is a new repository, run: "
        f"`python <skill-dir>/scripts/course.py init --workspace \"{ws}\" --id <course-id> --name <课程名> --source \"<课件目录>\" --term <学期> --json`; "
        "if this is the wrong directory, pass `--workspace <repo-root>` instead of relying on cwd."
    )


def find_workspace(raw: str | None) -> Path:
    if raw:
        return Path(raw).expanduser().resolve()
    env = __import__("os").environ.get("COURSE_WORKSPACE")
    if env:
        return Path(env).expanduser().resolve()
    here = Path.cwd().resolve()
    for parent in (here, *here.parents):
        if (parent / "registry.yaml").exists():
            return parent
    return here


def resolve(ws: Path, value: str | Path) -> Path:
    p = Path(value).expanduser()
    return p if p.is_absolute() else (ws / p).resolve()


def load_yaml(path: Path, default):
    if not path.exists():
        return default
    return yaml.safe_load(path.read_text(encoding="utf-8")) or default


def save_yaml(path: Path, data) -> None:
    atomic_write_text(
        path,
        yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=120),
    )


def load_registry(ws: Path) -> dict:
    path = ws / "registry.yaml"
    reg = load_config_yaml(path, {}, "registry config")
    if path.exists():
        validate_registry_config(reg, path)
    reg.setdefault("version", 1)
    reg.setdefault("knowledge_base", DEFAULT_KB)
    reg.setdefault("vault_target", "")
    reg.setdefault("courses", [])
    return reg


def save_registry(ws: Path, reg: dict) -> None:
    save_yaml(ws / "registry.yaml", reg)


def course_root(ws: Path, cid: str) -> Path:
    return ws / "courses" / cid


def load_course(ws: Path, cid: str) -> dict:
    p = course_root(ws, cid) / "course.yaml"
    if not p.exists():
        hint = ""
        if not (ws / "registry.yaml").exists():
            hint = " (workspace has no registry.yaml; run `course.py init` or pass --workspace <repo-root>)"
        raise FileNotFoundError(f"course not found: {cid} ({p}){hint}")
    course = load_config_yaml(p, {}, "course config")
    validate_course_config(course, p)
    return course


def save_course(ws: Path, cid: str, course: dict) -> None:
    save_yaml(course_root(ws, cid) / "course.yaml", course)


def find_registry_entry(reg: dict, cid: str) -> dict | None:
    for c in reg.get("courses", []):
        if c.get("id") == cid:
            return c
    return None


def upsert_registry(reg: dict, course: dict) -> None:
    cid = course["id"]
    entry = find_registry_entry(reg, cid)
    if entry is None:
        entry = {"id": cid}
        reg.setdefault("courses", []).append(entry)
    entry.update(
        {
            "name": course.get("name", cid),
            "term": course.get("term", ""),
            "source_dir": str(course.get("source_dir", "")),
            "work_dir": f"courses/{cid}/work",
            "vault_dir": course.get("vault_dir", f"课程知识库/{course.get('name', cid)}"),
            "status": course.get("status", "empty"),
            "notes": int(course.get("stats", {}).get("notes", 0) or 0),
            "last_run": course.get("last_run"),
        }
    )


def knowledge_base_of(ws: Path, reg: dict) -> Path:
    raw = reg.get("knowledge_base", DEFAULT_KB)
    try:
        _require_str(raw, "knowledge_base", ws / "registry.yaml")
        return ensure_within(resolve(ws, raw), ws, "knowledge_base")
    except (ValueError, ConfigError) as exc:
        raise ConfigError(f"{ws / 'registry.yaml'}: invalid knowledge_base: {exc}") from exc


def vault_of(ws: Path, reg: dict, course: dict) -> Path:
    kb = knowledge_base_of(ws, reg)
    value = Path(course.get("vault_dir") or f"课程知识库/{course.get('name', course['id'])}")
    if value.is_absolute():
        target = value.resolve()
    elif value.parts and value.parts[0] == "课程知识库":
        target = (kb / Path(*value.parts[1:])).resolve()
    else:
        target = (kb / value).resolve()
    return ensure_within(target, kb, "vault_dir")


def work_dir_of(ws: Path, course: dict, cid: str | None = None) -> Path:
    raw = course.get("work_dir", f"courses/{cid or course.get('id')}/work")
    return ensure_within(resolve(ws, raw), ws, "work_dir")


def portable_source_path(ws: Path, src: Path, original: str) -> str:
    if original.startswith("~"):
        return original
    try:
        return str(src.resolve().relative_to(ws.resolve()))
    except ValueError:
        return str(src.resolve())


def list_sources(src: Path) -> list[Path]:
    if not src.exists():
        return []
    if src.is_file():
        return [src] if src.suffix.lower() in SOURCE_EXTS else []
    return sorted(
        p for p in src.iterdir()
        if p.is_file() and p.suffix.lower() in SOURCE_EXTS and not p.name.startswith("~$")
    )


def make_slug(name: str, used: set[str], index: int) -> str:
    stem = Path(name).stem
    m = re.search(r"第\s*(\d+)\s*章", stem)
    base = f"ch{int(m.group(1)):02d}" if m else f"deck{index:02d}"
    slug, n = base, 2
    while slug in used:
        slug = f"{base}_{n}"
        n += 1
    return slug


def ensure_slug_map(ws: Path, course: dict, files: list[Path], write: bool = True) -> dict:
    try:
        map_path = ensure_within(resolve(ws, course.get("slug_map", f"courses/{course['id']}/slug-map.json")), ws, "slug_map")
    except ValueError as exc:
        raise ConfigError(f"invalid slug_map path: {exc}") from exc
    mapping = load_yaml(map_path, {}) if map_path.exists() else {}
    if not isinstance(mapping, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in mapping.items()):
        raise ConfigError(f"{map_path}: slug_map must be a string-to-string JSON/YAML object")
    used = set(mapping.values())
    for i, p in enumerate(files, 1):
        if p.name not in mapping:
            mapping[p.name] = make_slug(p.name, used, i)
            used.add(mapping[p.name])
    if write:
        atomic_write_text(map_path, json.dumps(mapping, ensure_ascii=False, indent=2) + "\n")
    return mapping


def latest_files(course: dict) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for batch in course.get("batches", []):
        for f in batch.get("files", []):
            out[f.get("name", "")] = f
    return {k: v for k, v in out.items() if k}


def count_notes(vault: Path) -> int:
    if not vault.exists():
        return 0
    n = 0
    for p in vault.rglob("*.md"):
        s = str(p)
        if "99_待审核/drafts" in s or "99_待审核/冲突" in s or "99_待审核/backups" in s:
            continue
        n += 1
    return n


def count_images(work: Path) -> int:
    d = work / "slide_images"
    if not d.exists():
        return 0
    return sum(1 for p in d.rglob("*") if p.suffix.lower() in {".jpg", ".jpeg", ".png"})


def update_stats(ws: Path, course: dict, reg: dict) -> None:
    work = work_dir_of(ws, course)
    files = latest_files(course)
    extracted = []
    for name, f in files.items():
        slug = f.get("slug")
        if slug and (work / "extracted" / f"{slug}.json").exists():
            extracted.append(f)
    stats = course.setdefault("stats", {})
    stats["source_files"] = len(files)
    stats["source_pages"] = sum(int(f.get("pages", 0) or 0) for f in files.values())
    stats["extracted_files"] = len(extracted)
    stats["extracted_pages"] = sum(int(f.get("pages", 0) or 0) for f in extracted)
    stats["notes"] = count_notes(vault_of(ws, reg, course))
    stats["slide_images"] = count_images(work)
    course["last_run"] = today()


def update_index(ws: Path, reg: dict) -> Path:
    kb = knowledge_base_of(ws, reg)
    out_dir = kb / "00_总览"
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for entry in reg.get("courses", []):
        cid = entry.get("id", "")
        try:
            course = load_course(ws, cid)
        except FileNotFoundError:
            course = {}
        name = course.get("name") or entry.get("name") or cid
        stats = course.get("stats", {})
        notes = int(stats.get("notes", entry.get("notes", 0)) or 0)
        status = course.get("status", entry.get("status", "empty"))
        label = STATUS_LABELS.get(status, status)
        moc = kb / name / "00_课程总览" / f"{name}-MOC.md"
        link = f"[[{name}/00_课程总览/{name}-MOC\\|{name}]]" if moc.exists() else "—"
        rows.append(
            f"| {name} | {course.get('term') or '—'} | {notes} | {label} | "
            f"{course.get('last_run') or '—'} | {link} |"
        )
    body = "\n".join(
        [
            "# 全部课程",
            "",
            "> 课程知识库总入口。本页由 `course.py` 自动生成，请勿手工编辑。",
            "",
            "## 课程索引",
            "",
            "| 课程 | 学期 | 笔记 | 状态 | 最后更新 | MOC |",
            "|---|---|---:|---|---|---|",
            *rows,
            "",
            "## 使用规则",
            "",
            "- 所有课程共用一个 Obsidian 库；课程子目录内不放 `.obsidian`。",
            "- 每篇生成笔记的 frontmatter 带 `course`、`course_id`、`term`。",
            "- 跨课程不自动合并同名概念；跨课程链接用路径限定。",
            "- 每门课的待确认内容在各自的 `99_待审核/待审核清单.md`。",
            "",
        ]
    )
    path = out_dir / "全部课程.md"
    atomic_write_text(path, body)
    return path


def run(cmd: list[str], dry: bool = False) -> subprocess.CompletedProcess:
    if dry:
        print("DRY", " ".join(str(c) for c in cmd))
        return subprocess.CompletedProcess(cmd, 0, "", "")
    return subprocess.run(cmd, text=True, capture_output=True)


def backup_file(ws: Path, src: Path, backup_root: Path | None = None) -> str | None:
    src = Path(src)
    if not src.exists() or not src.is_file():
        return None
    root = backup_root or (ws / "backups" / f"config-{stamp()}")
    try:
        rel = src.resolve().relative_to(ws.resolve())
    except ValueError:
        rel = Path(src.name)
    dest = ensure_within(root / rel, ws, "backup")
    atomic_copy2(src, dest)
    return str(dest)


def cmd_init(args) -> None:
    ws = find_workspace(args.workspace)
    cid = args.id.strip()
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,63}", cid):
        fail("course id must be lowercase letters/digits/hyphens, 2-64 chars", args.json)
    if (not args.name.strip() or args.name.strip() in (".", "..")
            or re.search(r'[\\/:*?"<>|#^\[\]\x00-\x1f]', args.name)):
        fail("course name contains unsafe path characters", args.json)
    root = course_root(ws, cid)
    ws_state = workspace_status(ws)
    warnings: list[str] = []
    backups: list[str] = []
    if ws_state["initialized"]:
        warnings.append("existing registry.yaml found; the new course will be appended and 00_总览/全部课程.md may be rewritten (backed up first)")
    elif ws_state["non_empty"]:
        warnings.append("workspace is non-empty but has no registry.yaml; init will add registry.yaml/courses/课程知识库 without deleting existing files; review/backup first")
    else:
        warnings.append("workspace is empty/new; initializing a fresh course workspace")
    existing_course = (root / "course.yaml").exists()
    if existing_course and not args.force:
        fail(f"course already exists: {root}/course.yaml (use --force only with explicit user confirmation)", args.json)
    if args.force and existing_course:
        warnings.append("--force: existing course.yaml will be reset (stats/batches cleared); confirm with user")
    src = Path(args.source).expanduser()
    if not src.is_absolute():
        src = (ws / src).resolve()
    files = list_sources(src) if src.exists() else []
    if not src.exists():
        msg = f"source directory does not exist yet: {src}; course would have 0 source files"
        if not args.allow_empty_source:
            fail(msg + " (confirm with user or pass --allow-empty-source)", args.json)
        warnings.append(msg + " (allowed by --allow-empty-source)")
    elif not files:
        msg = f"source directory has no .pptx/.pdf/.docx files: {src}"
        if not args.allow_empty_source:
            fail(msg + " (confirm with user or pass --allow-empty-source)", args.json)
        warnings.append(msg + " (allowed by --allow-empty-source)")
    backup_root = ws / "backups" / f"config-{stamp()}" if (ws_state["initialized"] or existing_course) else None
    if backup_root is not None:
        if (ws / "registry.yaml").exists():
            b = backup_file(ws, ws / "registry.yaml", backup_root)
            if b: backups.append(b)
        if existing_course:
            b = backup_file(ws, root / "course.yaml", backup_root)
            if b: backups.append(b)
    for sub in ("parsed", "pages", "extract_input", "extracted", "slide_images", "reports", "history"):
        (root / "work" / sub).mkdir(parents=True, exist_ok=True)
    reg = load_registry(ws)
    kb = knowledge_base_of(ws, reg)
    index_path = kb / "00_总览" / "全部课程.md"
    if index_path.exists():
        if backup_root is None:
            backup_root = ws / "backups" / f"config-{stamp()}"
        b = backup_file(ws, index_path, backup_root)
        if b: backups.append(b)
    course = {
        "id": cid,
        "name": args.name,
        "term": args.term or "",
        "created": today(),
        "last_run": None,
        "status": "empty",
        "source_dir": portable_source_path(ws, src, args.source),
        "work_dir": f"courses/{cid}/work",
        "vault_dir": f"课程知识库/{args.name}",
        "slug_map": f"courses/{cid}/slug-map.json",
        "stats": {
            "source_files": 0,
            "source_pages": 0,
            "extracted_files": 0,
            "extracted_pages": 0,
            "concepts": 0,
            "examples": 0,
            "relations": 0,
            "notes": 0,
            "slide_images": 0,
            "formulas": 0,
        },
        "batches": [],
    }
    mapping = ensure_slug_map(ws, course, files)
    save_course(ws, cid, course)
    upsert_registry(reg, course)
    save_registry(ws, reg)
    index = update_index(ws, reg)
    vault_of(ws, reg, course).mkdir(parents=True, exist_ok=True)
    emit(
        {
            "ok": True,
            "course": cid,
            "name": args.name,
            "workspace": str(ws),
            "source_dir": str(src),
            "source_files": len(files),
            "slug_map": mapping,
            "index": str(index),
            "workspace_initialized_before": ws_state["initialized"],
            "warnings": warnings,
            "backups": backups,
            "next": f"course.py ingest --course {cid}",
        },
        args.json,
    )


def cmd_list(args) -> None:
    ws = find_workspace(args.workspace)
    reg = load_registry(ws)
    rows = []
    for entry in reg.get("courses", []):
        try:
            course = load_course(ws, entry["id"])
        except FileNotFoundError:
            course = entry
        rows.append(
            {
                "id": course.get("id"),
                "name": course.get("name"),
                "status": course.get("status"),
                "notes": course.get("stats", {}).get("notes", 0),
                "last_run": course.get("last_run"),
                "source_dir": course.get("source_dir"),
            }
        )
    emit({"ok": True, "workspace": str(ws), "courses": rows}, args.json)


def cmd_status(args) -> None:
    ws = find_workspace(args.workspace)
    reg = load_registry(ws)
    try:
        course = load_course(ws, args.course)
    except FileNotFoundError as exc:
        fail(str(exc), args.json)
    work = work_dir_of(ws, course, args.course)
    vault = vault_of(ws, reg, course)
    files = latest_files(course)
    rows = []
    for name, f in sorted(files.items()):
        slug = f.get("slug", "")
        rows.append(
            {
                "name": name,
                "slug": slug,
                "pages": f.get("pages", 0),
                "parsed": (work / "pages" / slug / "pages_enriched.jsonl").exists() if slug else False,
                "extracted": (work / "extracted" / f"{slug}.json").exists() if slug else False,
                "slides": bool(slug and (work / "slide_images" / slug).exists()),
                "status": f.get("status", ""),
            }
        )
    synth = (work / "synthesis.json").exists()
    emit(
        {
            "ok": True,
            "course": course,
            "work_dir": str(work),
            "vault_dir": str(vault),
            "notes": count_notes(vault),
            "synthesis": synth,
            "files": rows,
        },
        args.json,
    )


def cmd_ingest(args) -> None:
    ws = find_workspace(args.workspace)
    try:
        course = load_course(ws, args.course)
    except FileNotFoundError as exc:
        fail(str(exc), args.json)
    src = resolve(ws, course.get("source_dir", ""))
    files = list_sources(src)
    if not files:
        fail(f"no source files in {src}", args.json)
    if args.only:
        wanted = set(args.only)
        files = [p for p in files if p.name in wanted or Path(p.name).stem in wanted]
        if not files:
            fail(f"--only matched no files: {sorted(wanted)}", args.json)
    mapping = ensure_slug_map(ws, course, list_sources(src))
    work = work_dir_of(ws, course, args.course)
    work.mkdir(parents=True, exist_ok=True)
    previous = latest_files(course)
    processed, skipped, failed = [], [], []
    warnings: list[str] = []
    if args.force:
        warnings.append("--force: files will be re-parsed even if unchanged; previous pages/parsed are archived to work/history before overwrite; confirm with user")
    entries = []
    history_root = work / "history" / (stamp() + ("-force" if args.force else "-changed"))
    for p in files:
        slug = mapping[p.name]
        digest = sha256(p)
        prev = previous.get(p.name)
        parsed_ok = (work / "pages" / slug / "pages_enriched.jsonl").exists()
        if prev and prev.get("sha256") == digest and parsed_ok and not args.force:
            skipped.append(p.name)
            continue
        if args.force or (prev and prev.get("sha256") != digest):
            archive = history_root / slug
            archive.parent.mkdir(parents=True, exist_ok=True)
            if (work / "pages" / slug).exists():
                shutil.copytree(work / "pages" / slug, archive, dirs_exist_ok=True)
            if (work / "parsed" / slug).exists():
                shutil.copytree(work / "parsed" / slug, archive / "parsed", dirs_exist_ok=True)
        cmd = [
            sys.executable,
            str(HERE / "batch_parse.py"),
            "--input", str(p),
            "--out", str(work),
            "--slug-map", str(ensure_within(resolve(ws, course.get("slug_map", f"courses/{args.course}/slug-map.json")), ws, "slug_map")),
            "--course", course.get("name", args.course),
        ]
        if args.ocr:
            cmd.append("--ocr")
        result = run(cmd)
        if result.returncode != 0:
            failed.append({"file": p.name, "error": (result.stderr or result.stdout).strip()[-800:]})
            continue
        manifest_path = work / "pages" / slug / "manifest.json"
        manifest = load_yaml(manifest_path, {})
        if not manifest_path.exists() or manifest.get("status") != "ok":
            failed.append({"file": p.name,
                           "error": f"parse manifest not ok: {manifest.get('status', 'missing')}"})
            continue
        entries.append(
            {
                "name": p.name,
                "slug": slug,
                "sha256": digest,
                "pages": int(manifest.get("page_count") or manifest.get("parsed_page_count") or 0),
                "status": "parsed",
                "parsed_at": today(),
            }
        )
        processed.append(p.name)
    if entries:
        course.setdefault("batches", []).append(
            {"id": f"{today()}-{stamp()}", "added": today(), "status": "parsed", "files": entries}
        )
    update_stats(ws, course, load_registry(ws))
    if entries:
        course["status"] = "ingested"
    save_course(ws, args.course, course)
    reg = load_registry(ws)
    upsert_registry(reg, course)
    save_registry(ws, reg)
    emit(
        {
            "ok": not failed,
            "course": args.course,
            "processed": processed,
            "skipped": skipped,
            "failed": failed,
            "warnings": warnings,
            "next": f"course.py slides --course {args.course}" if processed else "nothing to do",
        },
        args.json,
    )
    if failed:
        raise SystemExit(1)


def cmd_slides(args) -> None:
    ws = find_workspace(args.workspace)
    try:
        course = load_course(ws, args.course)
    except FileNotFoundError as exc:
        fail(str(exc), args.json)
    src = resolve(ws, course.get("source_dir", ""))
    files = list_sources(src)
    if args.only:
        wanted = set(args.only)
        files = [p for p in files if p.name in wanted or Path(p.name).stem in wanted]
    mapping = ensure_slug_map(ws, course, list_sources(src))
    work = work_dir_of(ws, course, args.course)
    rendered, skipped, failed = [], [], []
    warnings: list[str] = []
    if args.force:
        warnings.append("--force: existing slide images will be re-rendered/overwritten in place; previous images are not automatically backed up; confirm with user")
    for p in files:
        slug = mapping[p.name]
        out = work / "slide_images" / slug
        existing = list(out.glob("*.jpg")) + list(out.glob("*.png")) if out.exists() else []
        if existing and not args.force:
            skipped.append(p.name)
            continue
        if p.suffix.lower() == ".pptx":
            cmd = [
                sys.executable,
                str(HERE / "render_slide_images.py"),
                "--pptx", str(p),
                "--out", str(out),
                "--engine", args.engine,
            ]
            result = run(cmd)
        elif p.suffix.lower() == ".pdf":
            pdftoppm = shutil.which("pdftoppm")
            if not pdftoppm:
                failed.append({"file": p.name, "error": "pdftoppm not found"})
                continue
            out.mkdir(parents=True, exist_ok=True)
            result = run([pdftoppm, "-jpeg", "-r", "120", str(p), str(out / "slide")])
            if result.returncode == 0:
                images = sorted(out.glob("slide*.jpg"))
                atomic_write_text(
                    out / "manifest.json",
                    json.dumps(
                        {"source_file": p.name, "engine": "pdftoppm", "images": [x.name for x in images],
                         "page_count": len(images)},
                        ensure_ascii=False, indent=2,
                    ),
                )
        else:
            failed.append({"file": p.name, "error": "slide rendering supports PPTX/PDF only"})
            continue
        if result.returncode != 0:
            failed.append({"file": p.name, "error": (result.stderr or result.stdout).strip()[-800:]})
        elif p.suffix.lower() == ".pptx":
            manifest_path = out / "manifest.json"
            try:
                slide_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            except Exception as exc:
                failed.append({"file": p.name, "error": f"slide manifest unreadable: {exc}"})
                continue
            if slide_manifest.get("failures") or slide_manifest.get("rendered") != slide_manifest.get("page_count"):
                failed.append({"file": p.name, "error": json.dumps(
                    {"failures": slide_manifest.get("failures"),
                     "rendered": slide_manifest.get("rendered"),
                     "page_count": slide_manifest.get("page_count")}, ensure_ascii=False)[:800]})
            else:
                rendered.append(p.name)
        else:
            rendered.append(p.name)
    update_stats(ws, course, load_registry(ws))
    save_course(ws, args.course, course)
    reg = load_registry(ws)
    upsert_registry(reg, course)
    save_registry(ws, reg)
    emit(
        {
            "ok": not failed,
            "course": args.course,
            "rendered": rendered,
            "skipped": skipped,
            "failed": failed,
            "warnings": warnings,
            "next": f"course.py check --course {args.course}",
        },
        args.json,
    )
    if failed:
        raise SystemExit(1)


def cmd_check(args) -> None:
    ws = find_workspace(args.workspace)
    try:
        course = load_course(ws, args.course)
    except FileNotFoundError as exc:
        fail(str(exc), args.json)
    work = work_dir_of(ws, course, args.course)
    files = latest_files(course)
    missing_parse, missing_extract, changed = [], [], []
    for name, f in sorted(files.items()):
        slug = f.get("slug", "")
        src = resolve(ws, course.get("source_dir", "")) / name
        if src.exists() and f.get("sha256") and sha256(src) != f["sha256"]:
            changed.append(name)
        if not slug or not (work / "pages" / slug / "pages_enriched.jsonl").exists():
            missing_parse.append(name)
        if not slug or not (work / "extracted" / f"{slug}.json").exists():
            missing_extract.append(name)
    synth = (work / "synthesis.json").exists()
    reg = load_registry(ws)
    vault = vault_of(ws, reg, course)
    notes = count_notes(vault)
    extracted_count = len(files) - len(missing_extract)
    if not files:
        stage = "empty"
    elif missing_parse:
        stage = "ingested"
    elif missing_extract and extracted_count > 0:
        stage = "partial"
    elif missing_extract:
        stage = "ingested"
    elif not synth:
        stage = "extracted"
    elif notes == 0:
        stage = "synthesized"
    else:
        stage = course.get("status", "published")
    next_steps = []
    if missing_parse:
        next_steps.append(f"course.py ingest --course {args.course}")
    if changed and not missing_parse:
        next_steps.append(f"course.py ingest --course {args.course} (changed_since_ingest)")
    if missing_extract:
        next_steps.append("EXTRACT: " + ", ".join(missing_extract))
    if not synth and not missing_extract:
        next_steps.append("SYNTHESIZE: write " + str(work / "synthesis.json"))
    if synth:
        next_steps.append(f"course.py publish --course {args.course} --draft")
    emit(
        {
            "ok": True,
            "course": args.course,
            "stage": stage,
            "files": len(files),
            "missing_parse": missing_parse,
            "missing_extract": missing_extract,
            "changed_since_ingest": changed,
            "stale": bool(changed),
            "synthesis": synth,
            "notes": notes,
            "next": next_steps,
        },
        args.json,
    )


def cmd_publish(args) -> None:
    ws = find_workspace(args.workspace)
    try:
        course = load_course(ws, args.course)
    except FileNotFoundError as exc:
        fail(str(exc), args.json)
    work = work_dir_of(ws, course, args.course)
    synth = work / "synthesis.json"
    extracted = work / "extracted"
    if not synth.exists():
        fail(f"missing {synth}; run SYNTHESIZE first", args.json)
    if not extracted.exists() or not any(extracted.glob("*.json")):
        fail(f"missing extraction JSON in {extracted}", args.json)
    reg = load_registry(ws)
    vault = vault_of(ws, reg, course)
    reports_dir = work / "reports"
    report_path = reports_dir / ("build-report-dry-run.json" if args.dry_run else f"build-report-{stamp()}.json")
    cmd = [
        sys.executable,
        str(HERE / "build_obsidian.py"),
        "--synthesis", str(synth),
        "--extractions", str(extracted),
        "--vault", str(vault),
        "--max-images", str(args.max_images),
        "--report", str(report_path),
    ]
    if args.dry_run:
        cmd.append("--dry-run")
    elif args.draft:
        cmd.append("--draft")
    else:
        cmd.append("--publish")
    course_yaml = course_root(ws, args.course) / "course.yaml"
    if course_yaml.exists() and course.get("render"):
        cmd += ["--render-config", str(course_yaml)]
    if (work / "slide_images").exists():
        cmd += ["--slide-images", str(work / "slide_images")]
    if (work / "pages").exists():
        cmd += ["--pages-dir", str(work / "pages")]
    result = run(cmd)
    report: dict = {"ok": False, "course": args.course,
                    "mode": "dry-run" if args.dry_run else ("draft" if args.draft else "publish")}
    if result.returncode != 0:
        report["error"] = (result.stderr or result.stdout).strip()[-1200:]
        emit(report, args.json)
        raise SystemExit(1)
    build = None
    if not args.dry_run and report_path.exists():
        try:
            build = json.loads(report_path.read_text(encoding="utf-8"))
        except Exception:
            build = None
    if build is None:
        # fallback: find the last JSON-looking line, ignore human warning lines
        for line in reversed(result.stdout.strip().splitlines()):
            line = line.strip()
            if line.startswith("{"):
                try:
                    build = json.loads(line)
                    break
                except Exception:
                    continue
    if build is None:
        report["error"] = "build report missing/unparseable: " + (result.stdout or result.stderr).strip()[-800:]
        emit(report, args.json)
        raise SystemExit(1)
    report["build"] = build
    if not args.dry_run:
        report["build_report"] = str(report_path)
    if args.dry_run:
        report.update({"ok": True, "vault": str(vault), "notes": count_notes(vault),
                       "status": course.get("status")})
        emit(report, args.json)
        return
    if not args.draft:
        course["stats"]["notes"] = count_notes(vault)
        update_stats(ws, course, reg)
        files = latest_files(course)
        all_extracted = all(
            (work / "extracted" / f"{f.get('slug')}.json").exists()
            for f in files.values() if f.get("slug")
        )
        course["status"] = "published" if all_extracted else "partial"
    elif args.draft:
        course["status"] = "synthesized"
    save_course(ws, args.course, course)
    upsert_registry(reg, course)
    save_registry(ws, reg)
    update_index(ws, reg)
    report["ok"] = (bool(build) and not build.get("conflicts")
                    and not build.get("broken_links"))
    report["vault"] = str(vault)
    report["notes"] = count_notes(vault)
    report["status"] = course["status"]
    emit(report, args.json)
    if not report["ok"]:
        raise SystemExit(1)


def cmd_audit(args) -> None:
    ws = find_workspace(args.workspace)
    reg = load_registry(ws)
    kb = knowledge_base_of(ws, reg)
    if not kb.exists():
        fail(f"knowledge base not found: {kb}", args.json)
    result = run([sys.executable, str(HERE / "audit_links.py"), "--vault", str(kb), "--json"])
    try:
        report = json.loads(result.stdout)
    except Exception:
        report = {"error": (result.stderr or result.stdout).strip()[-1200:]}
    md = [p for p in kb.rglob("*.md")
          if "99_待审核/drafts" not in str(p) and "99_待审核/冲突" not in str(p)
          and "99_待审核/backups" not in str(p)]
    dups = [n for n, c in Counter(p.name for p in md).items() if c > 1]
    report["duplicate_basenames"] = dups
    report["ok"] = not report.get("errors") and not dups
    emit(report, args.json)
    if not report["ok"]:
        raise SystemExit(1)


def cmd_index(args) -> None:
    ws = find_workspace(args.workspace)
    reg = load_registry(ws)
    path = update_index(ws, reg)
    emit({"ok": True, "index": str(path)}, args.json)


def cmd_doctor(args) -> None:
    ws = find_workspace(args.workspace)
    reg = load_registry(ws) if (ws / "registry.yaml").exists() else {}
    ws_state = workspace_status(ws, reg if (ws / "registry.yaml").exists() else None)
    py_ok, py_ver, py_hint = python_supported()
    mods = {m: has_module(m) for m in ("yaml", "pystache", "jsonschema", "PIL", "pypdf")}
    docling_path = resolve_executable("docling")
    pdftoppm = resolve_executable("pdftoppm")
    officecli = resolve_executable("officecli")
    soffice = resolve_executable("soffice") or resolve_executable("libreoffice")
    if not soffice and is_macos() and Path("/Applications/LibreOffice.app/Contents/MacOS/soffice").exists():
        soffice = "/Applications/LibreOffice.app/Contents/MacOS/soffice"
    powerpoint = (is_macos() and Path("/Applications/Microsoft PowerPoint.app").exists()) or (
        is_windows() and bool(shutil.which("powerpnt") or shutil.which("POWERPNT.EXE"))
    )
    ocr_ok = has_module("rapidocr") or has_module("rapidocr_onnxruntime")
    onnx_ok = has_module("onnxruntime")
    uv_path = resolve_executable("uv")
    kb = knowledge_base_of(ws, reg)
    def writable(path: Path) -> bool:
        probe = path
        while not probe.exists() and probe.parent != probe:
            probe = probe.parent
        return probe.exists() and os.access(probe, os.W_OK)
    kb_writable = writable(kb)
    course_paths = []
    missing_sources = []
    for entry in reg.get("courses", []) or []:
        cid = entry.get("id", "")
        try:
            course = load_course(ws, cid)
        except FileNotFoundError:
            course = entry
        src_raw = course.get("source_dir", "")
        src = resolve(ws, src_raw) if src_raw else None
        exists = bool(src and src.exists())
        course_paths.append({"id": cid, "source_dir": src_raw, "exists": exists})
        if src_raw and not exists:
            missing_sources.append(cid)
    required = {
        "python_version": py_ok,
        **mods,
        "docling": bool(docling_path),
    }
    engines = {"powerpoint": powerpoint, "libreoffice": bool(soffice), "officecli": bool(officecli)}
    ok = all(required.values()) and any(engines.values()) and bool(pdftoppm) and kb_writable
    hints = []
    if not py_ok:
        hints.append(py_hint)
    for m, present in mods.items():
        if not present:
            hints.append(f"Install Python package `{m}` into the Python running this script.")
    if not docling_path:
        hints.append("Install Docling in the active Python environment: `uv pip install --python <python> docling` (see references/docling-workflow.md).")
    if not any(engines.values()):
        hints.append("Install one slide renderer: Microsoft PowerPoint (macOS), LibreOffice (soffice), or officecli.")
    if not pdftoppm:
        hints.append("Install poppler-utils (provides pdftoppm) for PDF/PPTX page images.")
    if not kb_writable:
        hints.append(f"Knowledge base is not writable: {kb}")
    if missing_sources:
        hints.append("Missing course source_dir for: " + ", ".join(missing_sources)
                     + "; run `course.py relocate --course <id> --source <path>`.")
    if not ws_state["initialized"]:
        hints.append(init_reminder(ws))
        if ws_state["non_empty"]:
            hints.append("Directory is non-empty and has no registry.yaml; before init confirm this is the intended workspace and back up existing index/config files.")
    checks = {
        "python": py_ver,
        "python_supported": py_ok,
        **mods,
        "docling": bool(docling_path),
        "docling_path": docling_path,
        "pdftoppm": pdftoppm,
        "officecli": officecli,
        "libreoffice": soffice,
        "powerpoint": powerpoint,
        "onnxruntime": onnx_ok,
        "rapidocr": ocr_ok,
        "uv": uv_path,
        "knowledge_base": str(kb),
        "knowledge_base_writable": kb_writable,
        "courses": course_paths,
    }
    emit({"ok": ok, "checks": checks, "workspace": ws_state,
          "required_ok": all(required.values()),
          "slide_engine_ok": any(engines.values()), "hints": hints}, args.json)
    if not ok:
        raise SystemExit(1)



def cmd_relocate(args) -> None:
    ws = find_workspace(args.workspace)
    try:
        course = load_course(ws, args.course)
    except FileNotFoundError as exc:
        fail(str(exc), args.json)
    changed = False
    warnings = []
    if args.source:
        raw = args.source
        src = Path(raw).expanduser()
        if not src.is_absolute():
            src = (ws / src).resolve()
        if not src.exists():
            warnings.append(f"source directory does not exist yet: {src}")
        course["source_dir"] = portable_source_path(ws, src, raw)
        changed = True
    if args.vault_dir:
        if ".." in Path(args.vault_dir).parts:
            fail("vault_dir must not contain '..'", args.json)
        course["vault_dir"] = args.vault_dir
        changed = True
    if not changed:
        fail("nothing to relocate; provide --source and/or --vault-dir", args.json)
    save_course(ws, args.course, course)
    reg = load_registry(ws)
    upsert_registry(reg, course)
    save_registry(ws, reg)
    emit({"ok": True, "course": args.course, "source_dir": course.get("source_dir"),
          "vault_dir": course.get("vault_dir"), "warnings": warnings}, args.json)


def cmd_transform(args) -> None:
    ws = find_workspace(args.workspace)
    try:
        course = load_course(ws, args.course)
    except FileNotFoundError as exc:
        fail(str(exc), args.json)
    work = work_dir_of(ws, course, args.course)
    synth = work / "synthesis.json"
    if not synth.exists():
        fail(f"missing {synth}", args.json)
    cmd = [sys.executable, str(HERE / "transform_synthesis.py"), str(synth),
           "--transform", args.name, "--json"]
    if args.write:
        cmd.append("--write")
    result = run(cmd)
    if result.returncode != 0:
        fail((result.stderr or result.stdout).strip()[-1200:], args.json)
    try:
        tr = json.loads(result.stdout)
    except Exception:
        tr = {"ok": False, "raw": result.stdout.strip()[-800:]}
    report = {"ok": bool(tr.get("ok")), "course": args.course, "transform": args.name,
              "result": tr, "written": bool(args.write and tr.get("changes"))}
    if args.write and tr.get("changes") and (work / "extracted").exists():
        vr = run([sys.executable, str(HERE / "validate_synthesis.py"), str(synth),
                  "--extractions", str(work / "extracted"), "--strict-links"])
        report["validate"] = {"ok": vr.returncode == 0,
                              "output": (vr.stdout or vr.stderr).strip()[-1000:]}
        if vr.returncode != 0:
            report["ok"] = False
    emit(report, args.json)
    if not report["ok"]:
        raise SystemExit(1)


def cmd_sync_vault(args) -> None:
    ws = find_workspace(args.workspace)
    try:
        course = load_course(ws, args.course)
    except FileNotFoundError as exc:
        fail(str(exc), args.json)
    reg = load_registry(ws)
    kb = knowledge_base_of(ws, reg)
    staging = vault_of(ws, reg, course)
    if not staging.exists():
        fail(f"staging vault not found: {staging}", args.json)
    raw_target = args.target or reg.get("vault_target")
    if not raw_target:
        fail("vault_target not configured; pass --target or set registry.yaml vault_target", args.json)
    target_root = Path(raw_target).expanduser()
    if not target_root.is_absolute():
        target_root = (ws / target_root).resolve()
    target_root = target_root.resolve()
    if target_root in (Path("/"), Path.home().resolve()):
        fail(f"refusing unsafe sync target: {target_root}", args.json)
    dest_course = ensure_within(target_root / staging.name, target_root, "vault target")
    if dest_course == staging.resolve():
        fail("staging and target are the same directory", args.json)
    audit = run([sys.executable, str(HERE / "audit_links.py"), "--vault", str(kb), "--json"])
    audit_report = {}
    try:
        audit_report = json.loads(audit.stdout)
    except Exception:
        pass
    if audit.returncode != 0 or audit_report.get("error_count", 1) != 0:
        fail("staging audit failed; refusing to sync: " + json.dumps(
            {"errors": audit_report.get("errors", audit.stdout[-500:])}, ensure_ascii=False), args.json)
    plan, counts = [], Counter()
    target_only = []
    staging_files = {p.relative_to(staging): p for p in staging.rglob("*")
                     if p.is_file() and p.name not in (".DS_Store",) and ".obsidian" not in p.parts
                     and "99_待审核/backups" not in str(p.relative_to(staging))}
    for rel, src in sorted(staging_files.items()):
        dest = dest_course / rel
        if not dest.exists():
            state = "new"
        elif hashlib.sha256(src.read_bytes()).hexdigest() == hashlib.sha256(dest.read_bytes()).hexdigest():
            state = "same"
        else:
            state = "update"
        counts[state] += 1
        plan.append({"rel": str(rel), "status": state})
    if dest_course.exists():
        for p in dest_course.rglob("*"):
            if p.is_file() and p.name != ".DS_Store":
                rel = p.relative_to(dest_course)
                if rel not in staging_files:
                    target_only.append(str(rel))
    backup = None
    applied = bool(args.apply)
    if applied:
        if dest_course.exists():
            backups = ws / "backups"
            backups.mkdir(parents=True, exist_ok=True)
            backup_path = backups / f"vault-{dest_course.name}-{stamp()}.tar.gz"
            with tarfile.open(backup_path, "w:gz") as tf:
                tf.add(dest_course, arcname=dest_course.name)
            backup = str(backup_path)
        for item in plan:
            if item["status"] == "same":
                continue
            rel = Path(item["rel"])
            dst = ensure_within(dest_course / rel, target_root, "sync file")
            atomic_copy2(staging_files[rel], dst)
    emit({"ok": True, "course": args.course, "staging": str(staging),
          "target": str(dest_course), "applied": applied, "dry_run": not applied,
          "counts": dict(counts), "backup": backup, "target_only_count": len(target_only),
          "target_only_sample": target_only[:20], "plan_sample": plan[:20]}, args.json)

def main() -> None:
    ap = argparse.ArgumentParser(description="Course workspace manager")
    ap.add_argument("--workspace", help="workspace root (default: nearest registry.yaml)")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    sub = ap.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    common.add_argument("--workspace", default=argparse.SUPPRESS)

    p = sub.add_parser("init", parents=[common], help="create a course workspace and register it")
    p.add_argument("--id", required=True)
    p.add_argument("--name", required=True)
    p.add_argument("--source", required=True)
    p.add_argument("--term", default="")
    p.add_argument("--force", action="store_true",
                   help="DANGEROUS: overwrite existing course.yaml (backs it up first; confirm with user)")
    p.add_argument("--allow-empty-source", action="store_true",
                   help="allow missing/empty source_dir (confirm with user; otherwise init fails)")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("list", parents=[common], help="list courses")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("status", parents=[common], help="show one course")
    p.add_argument("--course", required=True)
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("ingest", parents=[common], help="parse new/changed courseware")
    p.add_argument("--course", required=True)
    p.add_argument("--ocr", action="store_true")
    p.add_argument("--only", nargs="+")
    p.add_argument("--force", action="store_true",
                   help="DANGEROUS: re-parse unchanged files (archives old pages/parsed first; confirm with user)")
    p.set_defaults(func=cmd_ingest)

    p = sub.add_parser("slides", parents=[common], help="render slide images")
    p.add_argument("--course", required=True)
    p.add_argument("--engine", choices=["auto", "powerpoint", "officecli", "libreoffice"], default="auto")
    p.add_argument("--only", nargs="+")
    p.add_argument("--force", action="store_true",
                   help="DANGEROUS: overwrite existing slide images in place (confirm with user)")
    p.set_defaults(func=cmd_slides)

    p = sub.add_parser("check", parents=[common], help="report pipeline state and next steps")
    p.add_argument("--course", required=True)
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("publish", parents=[common], help="build Obsidian notes")
    p.add_argument("--course", required=True)
    p.add_argument("--draft", action="store_true")
    p.add_argument("--publish", dest="publish_flag", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--max-images", type=int, default=2)
    p.set_defaults(func=cmd_publish)

    p = sub.add_parser("audit", parents=[common], help="audit the whole knowledge base")
    p.set_defaults(func=cmd_audit)

    p = sub.add_parser("index", parents=[common], help="regenerate 00_总览/全部课程.md")
    p.set_defaults(func=cmd_index)

    p = sub.add_parser("relocate", parents=[common], help="update a course's source_dir/vault_dir")
    p.add_argument("--course", required=True)
    p.add_argument("--source")
    p.add_argument("--vault-dir")
    p.set_defaults(func=cmd_relocate)

    p = sub.add_parser("transform", parents=[common], help="apply a named transform to synthesis.json")
    p.add_argument("--course", required=True)
    p.add_argument("--name", required=True, choices=sorted(TRANSFORMS))
    p.add_argument("--write", action="store_true",
                   help="write changes after backing up to work/history and re-validating; confirm with user (default dry-run)")
    p.set_defaults(func=cmd_transform)

    p = sub.add_parser("sync-vault", parents=[common], help="safely sync staging course notes to real vault (dry-run by default)")
    p.add_argument("--course", required=True)
    p.add_argument("--target", help="real vault root (default: registry.yaml vault_target)")
    p.add_argument("--apply", action="store_true",
                   help="write files after audit and timestamped backup; confirm with user first (default dry-run)")
    p.set_defaults(func=cmd_sync_vault)

    p = sub.add_parser("doctor", parents=[common], help="check local dependencies")
    p.set_defaults(func=cmd_doctor)

    args = ap.parse_args()
    try:
        args.func(args)
    except ConfigError as exc:
        fail(str(exc), getattr(args, "json", False))


if __name__ == "__main__":
    main()
