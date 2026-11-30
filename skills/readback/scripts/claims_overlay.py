#!/usr/bin/env python3
"""Tools for the typeset overlay of the reading site: <overlay dir>/<unit>.json (see references/overlay.md).

    python3 claims_overlay.py check  [UNIT ... | --all]     coverage, KaTeX rendering and fidelity against the dossiers
    python3 claims_overlay.py lint   [UNIT ... | --all]     style problems that the check does not see
    python3 claims_overlay.py polish [UNIT ...] [--dry]     one consistent pass over the overlay files

Run from inside a workspace (or give --ws DIR). The overlay directory is readback.json "site": {"overlay": DIR},
default book/site/claims-tex; --overlay DIR overrides both. `check` exits 1 on any problem. The KaTeX check needs
`node`; KaTeX is the vendored copy of the site (assets/site/vendor/katex/katex.min.js), or the module named by the
environment variable KATEX_MODULE. Without node or KaTeX the other parts of `check` still run, and it says that the
formulas were not rendered (exit 0 if nothing else is wrong). Standard library only.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ASSETS = next((d for d in (HERE.parent / "assets" / "site", HERE / "site") if d.is_dir()), HERE / "site")
DEFAULT_OVERLAY = "book/site/claims-tex"
WORD = re.compile(r"[A-Za-z]{4,}")
GREEK = ("alpha|beta|gamma|delta|epsilon|varepsilon|zeta|eta|theta|vartheta|iota|kappa|lambda|mu|nu|xi|pi|varpi|rho|"
         "varrho|sigma|tau|upsilon|phi|varphi|chi|psi|omega|Gamma|Delta|Theta|Lambda|Xi|Pi|Sigma|Phi|Psi|Omega")
SPAN = re.compile(r"\$\$[\s\S]+?\$\$|(?<!\\)\$(?:\\\$|[^$])+?(?<!\\)\$")
LINTS = [
    ("greek name as a word", re.compile(r"\\math(?:it|rm)\{(?:" + GREEK + r")\}")),
    ("item label set as math", re.compile(r"(?:^|\s)\(\$[a-z]{1,3}\$\)")),
    ("ASCII operator in math", re.compile(r"\$[^$]*(?:<=|>=|->|!=)[^$]*\$")),
    ("math symbol left in prose", re.compile(r"[≤≥≠∈∉⊂⊆⊗⊕→↦·∘√∑∏∫ℓ𝔪𝓑αβγδεζηθικλμνξπρστυφχψωΓΔΘΛΞΠΣΦΨΩ]")),
]
LABEL = re.compile(r"(^|\s)\(\$(?:\\mathit\{|\\mathrm\{)?([A-Za-z][A-Za-z0-9]{0,4}(?:'|′)?)\}?\$\)")
GREEK_WORD = re.compile(r"\\math(?:it|rm)\{(" + GREEK + r")\}")
ASCII = [("<=", r"\le "), (">=", r"\ge "), ("->", r"\to "), ("!=", r"\ne ")]


def jload(p: Path) -> dict:
    try:
        x = json.loads(p.read_text(encoding="utf-8"))
        return x if isinstance(x, dict) else {}
    except (OSError, ValueError):
        return {}


def find_ws(start: str | None) -> Path:
    d = Path(start).expanduser().resolve() if start else Path.cwd().resolve()
    for p in (d, *d.parents):
        if (p / "readback.json").is_file():
            return p
    sys.exit("claims_overlay: no readback.json here or above; run it inside a workspace or give --ws DIR")


class Overlay:
    def __init__(self, ws: Path, overlay: str | None):
        cfg = jload(ws / "readback.json")
        site = cfg.get("site") if isinstance(cfg.get("site"), dict) else {}
        self.ws = ws
        # --overlay is relative to the current folder; readback.json's setting is relative to the workspace
        self.dir = Path(overlay).expanduser().resolve() if overlay else ws / (site.get("overlay") or DEFAULT_OVERLAY)

    def units_with_overlay(self) -> list[str]:
        return sorted((p.stem for p in self.dir.glob("*.json")), key=lambda s: (not s.isdigit(), int(s) if s.isdigit() else 0, s))

    def originals(self, unit: str) -> dict:
        """The plain texts of a unit that an overlay entry may typeset: proof summaries and step claims, the
        dossier's summary and the members' texts."""
        U = self.ws / "reading" / "units" / unit
        out = {}
        for f in sorted((U / "proofs").glob("*.json")):
            d = jload(f)
            if isinstance(d.get("summary"), str) and d["summary"]:
                out[("proofs", f.name, "summary")] = d["summary"]
            for s in d.get("steps") or []:
                if isinstance(s, dict) and "id" in s:
                    out[("proofs", f.name, "steps", str(s["id"]))] = s.get("claim") or ""
        ud = jload(U / "unit.json")
        if isinstance(ud.get("summary"), str) and ud["summary"]:
            out[("dossier", "summary")] = ud["summary"]
        for m in ud.get("members") or []:
            if isinstance(m, dict) and m.get("text") and "id" in m:
                out[("members", m["id"])] = m["text"]
        return out

    def converted(self, unit: str) -> dict:
        d = jload(self.dir / f"{unit}.json")
        out = {}
        for fname, rec in (d.get("proofs") or {}).items():
            if not isinstance(rec, dict):
                continue
            if rec.get("summary") is not None:
                out[("proofs", fname, "summary")] = rec["summary"]
            for sid, s in (rec.get("steps") or {}).items():
                out[("proofs", fname, "steps", str(sid))] = s
        for mid, s in (d.get("members") or {}).items():
            out[("members", mid)] = s
        if isinstance(d.get("dossier"), dict) and d["dossier"].get("summary") is not None:
            out[("dossier", "summary")] = d["dossier"]["summary"]
        return {k: v for k, v in out.items() if isinstance(v, str)}


def katex_available() -> str | None:
    """None when the formulas can be rendered; else the reason they cannot."""
    if not shutil.which("node"):
        return "node was not found"
    mod = os.environ.get("KATEX_MODULE")
    if mod:
        return None if Path(mod).exists() or Path(mod, "package.json").exists() else f"KATEX_MODULE {mod} does not exist"
    return None if (ASSETS / "vendor" / "katex" / "katex.min.js").is_file() else "the vendored katex.min.js was not found"


def render_errors(items: list) -> list | str:
    """[[key, error, tex], …] for the spans that do not render, or a string saying why the check could not run."""
    r = subprocess.run(["node", str(ASSETS / "katex_check.js")], input=json.dumps(items), capture_output=True, text=True)
    if r.returncode != 0:
        return (r.stderr or "node failed").strip()[:300]
    return json.loads(r.stdout or "[]")


def check_unit(ov: Overlay, unit: str, katex: bool) -> list[str]:
    orig, conv = ov.originals(unit), ov.converted(unit)
    if not conv:
        return [f"{unit}: no overlay {ov.dir / (unit + '.json')}"]
    problems = []
    missing = [k for k in orig if k not in conv]
    extra = [k for k in conv if k not in orig]
    problems += [f"{unit}: missing {'/'.join(k[1:])}" for k in missing[:20]]
    if len(missing) > 20:
        problems.append(f"{unit}: ... {len(missing)} missing in all")
    problems += [f"{unit}: entry with no original {'/'.join(k[1:])}" for k in extra[:10]]
    if katex:
        res = render_errors([["/".join(k[1:]), v] for k, v in conv.items()])
        if isinstance(res, str):
            problems.append(f"{unit}: the KaTeX check did not run: {res}")
        else:
            problems += [f"{unit}: KaTeX {key}: {err} | {tex}" for key, err, tex in res]
    for k, o in orig.items():
        if k in conv:
            lost = [w for w in set(WORD.findall(o)) if w not in conv[k]]
            if lost:
                problems.append(f"{unit}: words lost in {'/'.join(k[1:])}: {', '.join(sorted(lost)[:8])}")
    return problems


def prose(s: str) -> str:
    """The string with its $…$ spans and `code` spans removed."""
    return re.sub(r"`[^`]*`", " ", SPAN.sub(" ", s))


def polish_text(s: str, count: Counter) -> str:
    def label(m):
        count["labels"] += 1
        return f"{m.group(1)}({m.group(2)})"
    s = LABEL.sub(label, s)

    def fix_span(m):
        t = m.group(0)
        t2 = GREEK_WORD.sub(lambda g: "\\" + g.group(1) + " ", t)
        count["greek"] += t2 != t
        t3 = t2
        for a, b in ASCII:
            t3 = t3.replace(a, b)
        count["ascii"] += t3 != t2
        return t3
    return SPAN.sub(fix_span, s)


def cmd_check(ov: Overlay, units: list[str]) -> int:
    why = katex_available()
    if why:
        print(f"NOTE: the formulas were not rendered ({why}); coverage and fidelity are still checked")
    total = 0
    for u in units:
        probs = check_unit(ov, u, why is None)
        print(f"{u}: {len(ov.originals(u))} strings, {len(ov.converted(u))} converted, {len(probs)} problems")
        for p in probs[:40]:
            print("  " + p)
        total += len(probs)
    return 1 if total else 0


def cmd_lint(ov: Overlay, units: list[str]) -> int:
    total = Counter()
    for u in units:
        c = Counter()
        for v in ov.converted(u).values():
            if any(not m.group(0).strip("$").strip() for m in SPAN.finditer(v)):
                c["empty formula"] += 1
            for name, rx in LINTS:
                if rx.search(prose(v) if name == "math symbol left in prose" else v):
                    c[name] += 1
        total.update(c)
        if c:
            print(f"{u}: " + ", ".join(f"{n} {k}" for k, n in c.most_common()))
    print("lint totals:", dict(total))
    return 0


def cmd_polish(ov: Overlay, units: list[str], dry: bool) -> int:
    for u in units:
        p = ov.dir / f"{u}.json"
        d = jload(p)
        count = Counter(labels=0, greek=0, ascii=0)
        for rec in (d.get("proofs") or {}).values():
            if not isinstance(rec, dict):
                continue
            if isinstance(rec.get("summary"), str) and rec["summary"]:
                rec["summary"] = polish_text(rec["summary"], count)
            for k, v in list((rec.get("steps") or {}).items()):
                if isinstance(v, str):
                    rec["steps"][k] = polish_text(v, count)
        for k, v in list((d.get("members") or {}).items()):
            if isinstance(v, str):
                d["members"][k] = polish_text(v, count)
        if isinstance(d.get("dossier"), dict) and isinstance(d["dossier"].get("summary"), str):
            d["dossier"]["summary"] = polish_text(d["dossier"]["summary"], count)
        if any(count.values()):
            print(f"{u}: {dict(count)}")
            if not dry:
                p.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("(dry run: nothing written)" if dry else "run `check` again")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="claims_overlay.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("--ws", help="the workspace (default: the one around the current folder)")
    ap.add_argument("--overlay", help="the overlay folder (default: readback.json site.overlay, else " + DEFAULT_OVERLAY + ")")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, h in (("check", "coverage, KaTeX rendering and fidelity against the dossiers (exit 1 on a problem)"),
                    ("lint", "style problems the check does not see"), ("polish", "one consistent pass over the overlay files")):
        p = sub.add_parser(name, help=h)
        p.add_argument("units", nargs="*", help="unit ids (default: every unit that has an overlay file)")
        p.add_argument("--all", action="store_true", help="every unit that has an overlay file")
        if name == "polish":
            p.add_argument("--dry", action="store_true", help="say what would change, write nothing")
    a = ap.parse_args(argv)
    ov = Overlay(find_ws(a.ws), a.overlay)
    units = [] if a.all else list(a.units)
    if not units:
        units = ov.units_with_overlay()
        if not units:
            print(f"no overlay files in {ov.dir}: the site shows the plain texts (this is allowed)")
            return 0
    if a.cmd == "check":
        return cmd_check(ov, units)
    if a.cmd == "lint":
        return cmd_lint(ov, units)
    return cmd_polish(ov, units, a.dry)


if __name__ == "__main__":
    sys.exit(main())
