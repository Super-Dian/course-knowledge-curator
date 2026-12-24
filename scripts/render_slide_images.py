#!/usr/bin/env python3
"""Render every slide of a PPTX to a review-friendly JPEG.

Engines:
  powerpoint - macOS + Microsoft PowerPoint: export PDF (renders Visio/OLE
               previews correctly), then rasterize with pdftoppm. Preferred.
  officecli  - cross-platform fallback; OLE/Visio objects become placeholders.

Batches for officecli are 3 pages; PowerPoint exports the whole deck at once.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

from PIL import Image

from ckw_utils import atomic_write_text, is_macos, is_windows, resolve_executable


def slides(path: Path) -> int:
    with zipfile.ZipFile(path) as z:
        return len([n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)])


def save_resized(src: Path, dest: Path, width: int, quality: int) -> None:
    im = Image.open(src).convert("RGB")
    if im.width > width:
        im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
    im.save(dest, quality=quality, optimize=True)


def has_powerpoint() -> bool:
    if is_macos():
        return Path("/Applications/Microsoft PowerPoint.app").exists()
    if is_windows():
        return bool(shutil.which("powerpnt") or shutil.which("POWERPNT.EXE"))
    return False


def has_libreoffice() -> bool:
    return bool(resolve_executable("soffice") or resolve_executable("libreoffice")
                or (is_macos() and Path("/Applications/LibreOffice.app/Contents/MacOS/soffice").exists()))


def has_officecli() -> bool:
    return bool(resolve_executable("officecli"))


def has_pdftoppm() -> bool:
    return bool(resolve_executable("pdftoppm"))


def choose_auto_engine() -> str:
    ppt, lo, cli, ppm = has_powerpoint(), has_libreoffice(), has_officecli(), has_pdftoppm()
    if ppt and ppm:
        return "powerpoint"
    if lo and ppm:
        return "libreoffice"
    if cli:
        return "officecli"
    if lo:
        return "libreoffice"
    if ppt:
        return "powerpoint"
    raise SystemExit(
        "No slide rendering engine available. Install one of: "
        "Microsoft PowerPoint (macOS), LibreOffice (soffice), or officecli; "
        "powerpoint/libreoffice also need pdftoppm (poppler-utils)."
    )


def powerpoint_running() -> bool:
    if not is_macos():
        return False
    return subprocess.run(["pgrep", "-x", "Microsoft PowerPoint"], capture_output=True).returncode == 0


def render_powerpoint(pptx: Path, out: Path, width: int, quality: int) -> tuple[int, list]:
    pdf = out / "_deck.pdf"
    pptx_s = str(pptx).replace("\\", "\\\\").replace('"', '\\"')
    pdf_s = str(pdf).replace("\\", "\\\\").replace('"', '\\"')
    script = (
        'tell application "Microsoft PowerPoint"\n'
        f'  open (POSIX file "{pptx_s}")\n'
        f'  save active presentation in (POSIX file "{pdf_s}") as save as PDF\n'
        '  close active presentation saving no\n'
        'end tell'
    )
    subprocess.run(["osascript", "-e", script], check=True, capture_output=True, timeout=600)
    from pypdf import PdfReader
    page_count = len(PdfReader(str(pdf)).pages)
    prefix = out / "_page"
    subprocess.run(["pdftoppm", "-jpeg", "-r", "120", str(pdf), str(prefix)],
                   check=True, capture_output=True, timeout=600)
    files = sorted(Path(p).resolve() for p in glob.glob(str(out / "_page-*.jpg")))
    for i, src in enumerate(files, 1):
        save_resized(src, out / f"p{i:03d}.jpg", width, quality)
    for p in out.glob("_page-*.jpg"):
        p.unlink()
    pdf.unlink(missing_ok=True)
    return page_count, ([] if len(files) == page_count else [{"error": f"pdf pages {page_count}, rasterized {len(files)}"}])


def render_libreoffice(pptx: Path, out: Path, width: int, quality: int) -> tuple[int, list]:
    soffice = resolve_executable("soffice") or resolve_executable("libreoffice")
    if not soffice and is_macos() and Path("/Applications/LibreOffice.app/Contents/MacOS/soffice").exists():
        soffice = "/Applications/LibreOffice.app/Contents/MacOS/soffice"
    if not soffice:
        raise SystemExit("LibreOffice (soffice) not found")
    failures = []
    with tempfile.TemporaryDirectory() as td:
        profile = Path(td) / "lo_profile"
        cache_dir = Path(td) / "fontcache"
        cache_dir.mkdir(parents=True, exist_ok=True)
        font_dirs = []
        for cand in ("/System/Library/Fonts", "/System/Library/Fonts/Supplemental",
                     "/Library/Fonts", "/usr/share/fonts", "/usr/local/share/fonts",
                     str(Path.home() / ".fonts"),
                     "/Applications/LibreOffice.app/Contents/Resources/fonts/truetype"):
            if Path(cand).exists():
                font_dirs.append(cand)
        fonts_conf = Path(td) / "fonts.conf"
        font_xml = "".join(f"  <dir>{d}</dir>\n" for d in font_dirs)
        atomic_write_text(
            fonts_conf,
            '<?xml version="1.0"?>\n<!DOCTYPE fontconfig SYSTEM "fonts.dtd">\n<fontconfig>\n'
            f'{font_xml}  <cachedir>{cache_dir}</cachedir>\n</fontconfig>\n')
        # LibreOffice needs a real file; atomic_write_text wrote it at the target path.
        env = dict(os.environ, FONTCONFIG_FILE=str(fonts_conf))
        subprocess.run(
            [soffice, f"-env:UserInstallation=file://{profile}", "--headless",
             "--convert-to", 'pdf:impress_pdf_Export:{"ExportHiddenSlides":{"type":"boolean","value":"true"}}', "--outdir", td, str(pptx)],
            check=True, capture_output=True, timeout=600, env=env)
        pdf = Path(td) / f"{pptx.stem}.pdf"
        if not pdf.exists():
            pdfs = list(Path(td).glob("*.pdf"))
            if not pdfs:
                raise RuntimeError("LibreOffice produced no PDF")
            pdf = pdfs[0]
        from pypdf import PdfReader
        page_count = len(PdfReader(str(pdf)).pages)
        prefix = out / "_page"
        subprocess.run(["pdftoppm", "-jpeg", "-r", "120", str(pdf), str(prefix)],
                       check=True, capture_output=True, timeout=600)
        files = sorted(Path(p).resolve() for p in glob.glob(str(out / "_page-*.jpg")))
        for i, src in enumerate(files, 1):
            save_resized(src, out / f"p{i:03d}.jpg", width, quality)
        for f in out.glob("_page-*.jpg"):
            f.unlink()
        if len(files) != page_count:
            failures.append({"error": f"pdf pages {page_count}, rasterized {len(files)}"})
    return page_count, failures


def render_officecli(pptx: Path, out: Path, batch: int, width: int, quality: int) -> tuple[int, list]:
    officecli = resolve_executable("officecli")
    if not officecli:
        raise SystemExit("officecli not found in PATH")
    total = slides(pptx)
    env = dict(os.environ, OFFICECLI_NO_AUTO_RESIDENT="1")
    failures = []
    with tempfile.TemporaryDirectory() as td:
        for start in range(1, total + 1, batch):
            end = min(total, start + batch - 1)
            strip = Path(td) / f"strip_{start}_{end}.png"
            cmd = [officecli, "view", str(pptx), "screenshot", "--page", f"{start}-{end}",
                   "-o", str(strip), "--screenshot-width", "1600"]
            try:
                subprocess.run(cmd, check=True, env=env, capture_output=True, timeout=120)
                im = Image.open(strip).convert("RGB")
                n = end - start + 1
                h = im.height // n
                for i in range(n):
                    page = start + i
                    crop = im.crop((0, i * h, im.width, (i + 1) * h))
                    if crop.width > width:
                        crop = crop.resize((width, round(crop.height * width / crop.width)), Image.LANCZOS)
                    crop.save(out / f"p{page:03d}.jpg", quality=quality, optimize=True)
            except Exception as exc:
                failures.append({"pages": [start, end], "error": str(exc)})
    return total, failures


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pptx", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--engine", choices=["auto", "powerpoint", "officecli", "libreoffice"], default="auto")
    ap.add_argument("--batch", type=int, default=3, help="officecli pages per strip")
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--quality", type=int, default=85)
    args = ap.parse_args()
    pptx = Path(args.pptx).resolve()
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    engine = args.engine
    if engine == "auto":
        engine = choose_auto_engine()
    if engine == "powerpoint" and not is_macos():
        raise SystemExit("PowerPoint rendering engine is only supported on macOS; use libreoffice or officecli")
    total, failures = 0, []
    started_app = False
    try:
        if engine == "powerpoint":
            started_app = not powerpoint_running()
            total, failures = render_powerpoint(pptx, out, args.width, args.quality)
        elif engine == "libreoffice":
            total, failures = render_libreoffice(pptx, out, args.width, args.quality)
        else:
            total, failures = render_officecli(pptx, out, args.batch, args.width, args.quality)
    finally:
        if started_app:
            subprocess.run(["osascript", "-e", 'tell application "Microsoft PowerPoint" to quit'],
                           capture_output=True, timeout=30)
    manifest = {"source_file": pptx.name, "engine": engine, "page_count": total,
                "rendered": len(list(out.glob("p*.jpg"))), "failures": failures}
    atomic_write_text(out / "manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
    print(json.dumps(manifest, ensure_ascii=False))
    if failures or manifest["rendered"] != total:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
