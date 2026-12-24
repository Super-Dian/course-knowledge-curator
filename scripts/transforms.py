#!/usr/bin/env python3
"""Reusable, idempotent text transforms for published-course customization.

Currently provides conservative inline-math detection/conversion for fields such
as concept key_points. Existing $...$ / $$...$$, backtick code, and wikilinks are
left untouched.
"""
from __future__ import annotations

import re
from typing import Callable

PROTECTED_RE = re.compile(r"(\$\$.*?\$\$|\$[^$\n]+\$|`[^`]*`|\[\[[^\]]*\]\])", re.S)
MATH_MARKERS = set("=<>^_~%→≤≥≠≈×÷±∞∑∫√∧∨∈∉⊂⊃∪∩⇒⇔\\")
GREEK = {
    "α": r"\alpha ", "β": r"\beta ", "γ": r"\gamma ", "δ": r"\delta ",
    "ε": r"\varepsilon ", "ζ": r"\zeta ", "η": r"\eta ", "θ": r"\theta ",
    "λ": r"\lambda ", "μ": r"\mu ", "ν": r"\nu ", "ξ": r"\xi ", "π": r"\pi ",
    "ρ": r"\rho ", "σ": r"\sigma ", "τ": r"\tau ", "φ": r"\varphi ",
    "χ": r"\chi ", "ψ": r"\psi ", "ω": r"\omega ", "Γ": r"\Gamma ",
    "Δ": r"\Delta ", "Θ": r"\Theta ", "Λ": r"\Lambda ", "Π": r"\Pi ",
    "Σ": r"\Sigma ", "Φ": r"\Phi ", "Ψ": r"\Psi ", "Ω": r"\Omega ",
}
SYMBOLS = {
    "×": r"\times ", "÷": r"\div ", "±": r"\pm ", "≤": r"\le ", "≥": r"\ge ",
    "≠": r"\ne ", "≈": r"\approx ", "→": r"\to ", "∞": r"\infty ",
    "·": r"\cdot ", "−": "-", "∑": r"\sum ", "∫": r"\int ",
    "∪": r"\cup ", "∩": r"\cap ", "∈": r"\in ", "∉": r"\notin ",
    "⊂": r"\subset ", "⊃": r"\supset ", "⇒": r"\Rightarrow ", "⇔": r"\Leftrightarrow ",
    "²": "^{2}", "³": "^{3}",
}

def _is_math_char(ch: str) -> bool:
    if ch.isascii():
        return ch.isalnum() or ch in " \t+-*/^_=<>()[]{}.,;:|!%&~'\"\\"
    o = ord(ch)
    if 0x0370 <= o <= 0x03FF or 0x2200 <= o <= 0x22FF or 0x0300 <= o <= 0x036F:
        return True
    if 0x2070 <= o <= 0x209F or o in (0x00B2, 0x00B3, 0x00B9, 0x00BD, 0x00BC):
        return True
    return ch in "×÷±−∞∑∫√∪∩∈∉⊂⊃⇒⇔≤≥≠≈·"

def _looks_like_math(seg: str) -> bool:
    s = seg.strip()
    if not s or not any(c.isalnum() for c in s):
        return False
    if any(ch in MATH_MARKERS for ch in s):
        return True
    if re.search(r"\b[A-Za-z][A-Za-z0-9_]*\s*\([^)]*[,=][^)]*\)", s):
        return True
    return False

def _to_latex(seg: str) -> str:
    s = seg.strip()
    for k, v in GREEK.items():
        s = s.replace(k, v)
    for k, v in SYMBOLS.items():
        s = s.replace(k, v)
    s = re.sub(r"√\s*\(([^()]+)\)", r"\\sqrt{\1}", s)
    s = s.replace("%", r"\%")
    s = re.sub(r"\s+", " ", s).strip()
    return s

def convert_inline_math(text: str) -> tuple[str, bool]:
    """Wrap conservative math-looking runs in $...$; existing math is untouched."""
    if not text or "$" in text:
        return text, False
    saved: list[str] = []
    def protect(m):
        saved.append(m.group(0))
        return f"\x00{len(saved)-1}\x00"
    masked = PROTECTED_RE.sub(protect, text)
    out: list[str] = []
    buf: list[str] = []
    changed = False

    def flush():
        nonlocal buf, changed
        if not buf:
            return
        raw = "".join(buf)
        buf = []
        if _looks_like_math(raw):
            lead = raw[:len(raw) - len(raw.lstrip())]
            trail = raw[len(raw.rstrip()):]
            out.append(f"{lead}${_to_latex(raw)}${trail}")
            changed = True
        else:
            out.append(raw)

    for ch in masked:
        if _is_math_char(ch):
            buf.append(ch)
        else:
            flush()
            out.append(ch)
    flush()
    result = "".join(out)
    result = re.sub(r"\x00(\d+)\x00", lambda m: saved[int(m.group(1))], result)
    return result, changed

def apply_math_fields(concept: dict, options: dict) -> tuple[dict, int]:
    """Return a shallow-updated concept copy applying render math options.

    Supported options:
      key_points_math: "latex"  -> convert concept.key_points strings
      math_fields: ["definition", "key_points", "conditions", "properties"]
    """
    opts = options or {}
    fields = set(opts.get("math_fields") or [])
    if opts.get("key_points_math") == "latex":
        fields.add("key_points")
    if not fields:
        return concept, 0
    out = dict(concept)
    changed = 0
    for field in fields:
        val = out.get(field)
        if isinstance(val, str):
            new, ch = convert_inline_math(val)
            if ch:
                out[field] = new
                changed += 1
        elif isinstance(val, list):
            new_list = []
            for item in val:
                if isinstance(item, str):
                    new, ch = convert_inline_math(item)
                    if ch:
                        changed += 1
                    new_list.append(new)
                else:
                    new_list.append(item)
            out[field] = new_list
    return out, changed

TRANSFORMS: dict[str, Callable[[dict, dict], dict]] = {
    "key_points_inline_math": lambda syn, opts: _transform_key_points(syn),
}

def _transform_key_points(syn: dict) -> dict:
    import copy
    out = copy.deepcopy(syn)
    changes = 0
    for c in out.get("concepts", []) or []:
        kps = c.get("key_points") or []
        new_kps = []
        for kp in kps:
            if isinstance(kp, str):
                new, ch = convert_inline_math(kp)
                if ch:
                    changes += 1
                new_kps.append(new)
            else:
                new_kps.append(kp)
        c["key_points"] = new_kps
    return {"synthesis": out, "changes": changes}
