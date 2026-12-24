#!/usr/bin/env python3
"""Shared safety utilities for course-knowledge-curator scripts."""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path


def atomic_write_text(path: Path, text: str, encoding: str = "utf-8") -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding=encoding, newline="\n") as fh:
            fh.write(text)
        if path.exists():
            try:
                os.chmod(tmp, path.stat().st_mode)
            except OSError:
                pass
        os.replace(tmp, path)
    except BaseException:
        try:
            tmp.unlink(missing_ok=True)
        finally:
            raise


def atomic_copy2(src: Path, dest: Path) -> None:
    src, dest = Path(src), Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{dest.name}.", suffix=".tmp", dir=str(dest.parent))
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        shutil.copy2(src, tmp)
        os.replace(tmp, dest)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def ensure_within(path: Path | str, root: Path | str, label: str = "path") -> Path:
    target = Path(path).expanduser().resolve()
    base = Path(root).expanduser().resolve()
    if target != base and base not in target.parents:
        raise ValueError(f"{label} escapes allowed root: {target} (root: {base})")
    return target


def resolve_executable(name: str) -> str | None:
    """Resolve a tool from the current Python env first, then PATH (Windows aware)."""
    suffixes = ["", ".exe", ".cmd", ".bat"] if os.name == "nt" else [""]
    venv_bin = Path(sys.executable).parent
    for suffix in suffixes:
        cand = venv_bin / f"{name}{suffix}"
        if cand.is_file() and os.access(cand, os.X_OK):
            return str(cand)
    found = shutil.which(name)
    if found:
        return found
    for suffix in suffixes:
        if not suffix:
            continue
        found = shutil.which(f"{name}{suffix}")
        if found:
            return found
    return None


def has_module(name: str) -> bool:
    import importlib.util
    return importlib.util.find_spec(name) is not None


def python_supported() -> tuple[bool, str, str]:
    version = ".".join(str(x) for x in sys.version_info[:3])
    ok = (3, 10) <= sys.version_info[:2] < (3, 13)
    hint = "" if ok else "Install Python 3.10–3.12 (e.g. `uv venv --python 3.12 .venv`)."
    return ok, version, hint


def is_macos() -> bool:
    return sys.platform == "darwin"


def is_windows() -> bool:
    return os.name == "nt"
