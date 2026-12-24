#!/usr/bin/env python3
"""Extract OMML equations from a PPTX and append them to per-page records.

Docling's PPTX backend keeps the text runs inside equations but drops the math
structure (fractions, sub/superscripts, overbars). This converter walks the
OMML tree directly from the slide XML and emits LaTeX.

Usage:
  python omml_latex.py <deck.pptx> <pages.jsonl> <out_pages.jsonl>
                        [--report report.json]
"""
from __future__ import annotations

import argparse
import json
import unicodedata
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PKG_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"

CHAR_MAP = {
    "∙": r"\cdot", "⋅": r"\cdot", "·": r"\cdot",
    "−": "-", "×": r"\times", "÷": r"\div",
    "≤": r"\le", "≥": r"\ge", "≠": r"\neq",
    "≈": r"\approx", "∞": r"\infty", "→": r"\to",
    "⇒": r"\Rightarrow", "⇔": r"\Leftrightarrow",
    "⊕": r"\oplus", "⊙": r"\odot", "∧": r"\land",
    "∨": r"\lor", "¬": r"\neg", "∈": r"\in",
    "∉": r"\notin", "∀": r"\forall", "∃": r"\exists",
    "∑": r"\sum", "∏": r"\prod", "∫": r"\int",
    "α": r"\alpha", "β": r"\beta", "γ": r"\gamma",
    "δ": r"\delta", "ε": r"\epsilon", "λ": r"\lambda",
    "μ": r"\mu", "π": r"\pi", "σ": r"\sigma",
    "φ": r"\varphi", "ω": r"\omega", "Δ": r"\Delta",
    "Σ": r"\Sigma", "Ω": r"\Omega",
    "⨁": r"\oplus", "⨀": r"\odot", "⨂": r"\otimes",
    "⋯": r"\cdots", "…": r"\ldots", "⋮": r"\vdots",
    "∼": r"\sim", "∝": r"\propto", "≡": r"\equiv",
    "̅": "", "¯": "", "ˉ": "", "̄": "",
}
ACCENTS = {
    "̅": r"\overline", "̄": r"\overline", "¯": r"\overline",
    "ˉ": r"\overline", "⃗": r"\vec", "̂": r"\hat",
    "̃": r"\tilde", "̇": r"\dot", "̈": r"\ddot",
}
NARY = {"∑": r"\sum", "∏": r"\prod", "∫": r"\int",
        "∮": r"\oint", "⋃": r"\bigcup", "⋂": r"\bigcap"}


def esc(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    out = []
    for ch in text:
        if ch in CHAR_MAP:
            mapped = CHAR_MAP[ch]
            if mapped and mapped[-1].isalpha():
                mapped += " "
            out.append(mapped)
        elif ch in "\\{}_%$#&^~":
            out.append("\\" + ch)
        else:
            out.append(ch)
    return "".join(out)


def txt(el: ET.Element) -> str:
    return "".join(el.itertext())


def val(el: ET.Element | None) -> str | None:
    if el is None:
        return None
    return el.get(M + "val") or el.get("val")


def group(el: ET.Element | None) -> str:
    if el is None:
        return ""
    return "".join(conv(c) for c in el)


def wrap(s: str) -> str:
    return "{" + s + "}" if len(s) > 1 else s


def conv(el: ET.Element) -> str:
    tag = el.tag.replace(M, "")
    if tag == "r":
        return esc(txt(el))
    if tag == "t":
        return esc(el.text or "")
    if tag in ("oMath", "oMathPara", "e", "num", "den", "sub", "sup", "deg", "fName"):
        return group(el)
    if tag == "sSub":
        base = group(el.find(M + "e"))
        sub = group(el.find(M + "sub"))
        return f"{wrap(base)}_{{{sub}}}"
    if tag == "sSup":
        base = group(el.find(M + "e"))
        sup = group(el.find(M + "sup"))
        return f"{wrap(base)}^{{{sup}}}"
    if tag == "sSubSup":
        base = group(el.find(M + "e"))
        sub = group(el.find(M + "sub"))
        sup = group(el.find(M + "sup"))
        return f"{wrap(base)}_{{{sub}}}^{{{sup}}}"
    if tag == "f":
        return rf"\frac{{{group(el.find(M + 'num'))}}}{{{group(el.find(M + 'den'))}}}"
    if tag == "rad":
        deg = group(el.find(M + "deg"))
        body = group(el.find(M + "e"))
        return rf"\sqrt[{deg}]{{{body}}}" if deg else rf"\sqrt{{{body}}}"
    if tag == "acc":
        pr = el.find(M + "accPr")
        ch = val(pr.find(M + "chr")) if pr is not None else None
        body = group(el.find(M + "e"))
        cmd = ACCENTS.get(ch or "", r"\overline")
        return rf"{cmd}{{{body}}}"
    if tag == "bar":
        return rf"\overline{{{group(el.find(M + 'e'))}}}"
    if tag == "d":
        pr = el.find(M + "dPr")
        beg_el = pr.find(M + "begChr") if pr is not None else None
        end_el = pr.find(M + "endChr") if pr is not None else None
        beg = val(beg_el) if beg_el is not None else None
        end = val(end_el) if end_el is not None else None
        if beg is None:
            beg = "("
        if end is None:
            end = {"(": ")", "[": "]", "{": "}", "|": "|", "‖": "‖", "<": ">"}.get(beg, ")")
        inner = group(el.find(M + "e"))
        beg_tex = "\\{" if beg == "{" else ("\\}" if beg == "}" else beg)
        end_tex = "\\}" if end == "}" else ("\\{" if end == "{" else end)
        return rf"\left{beg_tex}{inner}\right{end_tex}" if beg or end else inner
    if tag == "nary":
        pr = el.find(M + "naryPr")
        ch = val(pr.find(M + "chr")) if pr is not None else None
        op = NARY.get(ch or "", r"\sum")
        sub_hidden = (val(pr.find(M + "subHide")) or "0") == "1" if pr is not None else False
        sup_hidden = (val(pr.find(M + "supHide")) or "0") == "1" if pr is not None else False
        sub = "" if sub_hidden else group(el.find(M + "sub"))
        sup = "" if sup_hidden else group(el.find(M + "sup"))
        body = group(el.find(M + "e"))
        return op + (f"_{{{sub}}}" if sub else "") + (f"^{{{sup}}}" if sup else "") + f" {body}"
    if tag == "func":
        return group(el.find(M + "fName")) + group(el.find(M + "e"))
    if tag in ("limLow", "limUpp"):
        base = group(el.find(M + "e"))
        lim = group(el.find(M + "lim"))
        mark = "_" if tag == "limLow" else "^"
        return rf"{wrap(base)}{mark}{{{lim}}}"
    if tag == "m":
        rows = []
        for mr in el.findall(M + "mr"):
            rows.append(" & ".join(group(e) for e in mr.findall(M + "e")))
        return r"\begin{matrix}" + r" \\ ".join(rows) + r"\end{matrix}"
    if tag == "eqArr":
        rows = [group(e) for e in el.findall(M + "e")]
        return r"\begin{aligned}" + r" \\ ".join(rows) + r"\end{aligned}"
    if tag == "groupChr":
        pr = el.find(M + "groupChrPr")
        ch = val(pr.find(M + "chr")) if pr is not None else None
        pos = val(pr.find(M + "pos")) if pr is not None else None
        body = group(el.find(M + "e"))
        if ch in ("⏟",) or pos == "bot":
            return rf"\underbrace{{{body}}}"
        return rf"\overbrace{{{body}}}"
    # container-like unknown: recurse children
    return "".join(conv(c) for c in el)


def slide_files(zf: zipfile.ZipFile) -> list[str]:
    pres = ET.fromstring(zf.read("ppt/presentation.xml"))
    rels = ET.fromstring(zf.read("ppt/_rels/presentation.xml.rels"))
    rel_map = {r.get("Id"): r.get("Target") for r in rels.findall(PKG_REL + "Relationship")}
    out = []
    for sld in pres.findall(P + "sldIdLst/" + P + "sldId"):
        rid = sld.get(R + "id")
        target = rel_map.get(rid, "")
        if target:
            out.append("ppt/" + target.replace("../", ""))
    return out


def extract(pptx: Path) -> list[list[str]]:
    with zipfile.ZipFile(pptx) as zf:
        formulas = []
        for name in slide_files(zf):
            try:
                root = ET.fromstring(zf.read(name))
            except KeyError:
                formulas.append([])
                continue
            slide_formulas = []
            for om in root.iter(M + "oMath"):
                latex = conv(om).strip()
                if latex:
                    slide_formulas.append(latex)
            formulas.append(slide_formulas)
        return formulas


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("pptx")
    ap.add_argument("pages_jsonl")
    ap.add_argument("out_jsonl")
    ap.add_argument("--report")
    args = ap.parse_args()

    formulas = extract(Path(args.pptx))
    records = [json.loads(l) for l in Path(args.pages_jsonl).read_text(encoding="utf-8").splitlines() if l.strip()]
    by_page = {}
    for i, f in enumerate(formulas, start=1):
        by_page[i] = f

    total = 0
    pages_with = 0
    for rec in records:
        f = by_page.get(rec["page_number"], [])
        rec["formulas"] = f
        rec["formula_count"] = len(f)
        total += len(f)
        pages_with += 1 if f else 0

    out = Path(args.out_jsonl)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

    report = {"slides": len(formulas), "pages": len(records), "formulas": total,
              "pages_with_formulas": pages_with}
    if args.report:
        Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
