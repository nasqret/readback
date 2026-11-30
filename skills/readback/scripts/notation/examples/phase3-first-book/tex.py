"""TeX helpers for the typesetter: escaping, formula validation, mixed text."""
import re, subprocess, os, tempfile, json, hashlib
from pathlib import Path

PRE_MACROS = r"""
\providecommand{\ph}[1]{\mathord{\#_{#1}}}
\providecommand{\symit}[1]{#1}
\providecommand{\KP}[1]{K(#1)}
\providecommand{\EP}[2]{E(#1,#2)}
\providecommand{\scb}[1]{#1}
\providecommand{\aD}[1]{a(#1)}
\providecommand{\Ys}[2]{Y_{#2}(#1)}
\providecommand{\rhoD}[1]{\varrho(#1)}
\providecommand{\lvn}[1]{\mathrm{lvn}(#1)}
\providecommand{\td}[3]{\mathrm{td}(#1,#2,#3)}
\providecommand{\tdat}[3]{\mathrm{td}'(#1,#2,#3)}
\providecommand{\XD}[2]{X_{#2}(#1)}
\providecommand{\Dmu}[1]{\mu(#1)}
\providecommand{\thr}{\mathrm{thr}}
\providecommand{\fm}{\mathrm{fm}}
\providecommand{\cJ}{\mathcal{J}}
\providecommand{\kapD}[1]{\kappa(#1)}
\providecommand{\conj}[1]{\overline{#1}}
\providecommand{\stc}[1]{\mathrm{st}_{#1}}
\providecommand{\kap}[1]{\kappa_{#1}}
\providecommand{\sgO}[1]{\Sigma_{#1}}
\providecommand{\HT}{\mathrm{HT}}
\providecommand{\fq}{\mathfrak{q}}
\providecommand{\ED}[1]{E(#1)}
\providecommand{\extL}[1]{\tilde{L}_{#1}}
\providecommand{\fc}{\mathfrak{c}}
\providecommand{\CC}{\mathbb{C}}\providecommand{\RR}{\mathbb{R}}\providecommand{\ZZ}{\mathbb{Z}}\providecommand{\QQ}{\mathbb{Q}}
\providecommand{\Gl}{G_\ell}\providecommand{\Qlb}{\overline{\mathbb{Q}}_\ell}\providecommand{\F}{\mathbb{F}}\providecommand{\A}{\mathbb{A}}
"""

def hashkey(s):
    return hashlib.sha1(s.encode()).hexdigest()[:10]

def fix_formula(s):
    s = s or ""
    s = s.replace("\\\\", "\\\\")
    s = re.sub(r"#(\d)", lambda m: r"\ph{%s}" % m.group(1), s)
    s = s.replace("\\symit ", "\\symit")
    return s

def esc(t):
    """escape plain text for LaTeX."""
    if t is None:
        return ""
    t = str(t)
    rep = {"\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "#": r"\#", "%": r"\%", "&": r"\&", "_": r"\_", "^": r"\^{}", "~": r"\~{}", "$": r"\$"}
    return "".join(rep.get(c, c) for c in t)

def tt(t):
    return r"\texttt{" + esc(t) + "}"

BAD = set()
USED = []

def fm(s):
    """a formula (TeX math) from a proposal, as inline math; falls back to typewriter text if the formula is known to fail."""
    s = fix_formula(s)
    key = s
    USED.append(key)
    if key in BAD:
        return tt(s)
    return r"\ensuremath{" + s + "}"

_TOK = re.compile(r"(\\[A-Za-z]+(?:\s*\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}|\s*\[[^\]]*\])*|[A-Za-z0-9]+(?:_\{[^{}]*\}|_[A-Za-z0-9]|\^\{[^{}]*\}|\^[A-Za-z0-9]|')+)")

def mixed(t):
    """text that may contain $...$ math, raw TeX commands, a_b notation: returns LaTeX text."""
    if t is None:
        return ""
    t = str(t)
    out = []
    # split on $...$ spans first
    parts = re.split(r"(\$[^$]*\$)", t)
    for p in parts:
        if p.startswith("$") and p.endswith("$") and len(p) >= 2:
            out.append(fm(p[1:-1]))
            continue
        pos = 0
        for m in _TOK.finditer(p):
            out.append(esc(p[pos:m.start()]))
            out.append(fm(m.group(0)))
            pos = m.end()
        out.append(esc(p[pos:]))
    return "".join(out)

def validate(formulas, workdir):
    """compile every formula on its own line; return the set of those that raise an error."""
    work = Path(workdir)
    work.mkdir(parents=True, exist_ok=True)
    fl = sorted(set(formulas))
    lines = []
    for i, f in enumerate(fl):
        lines.append(r"\mbox{\ensuremath{%s}}\par" % f)     # one formula per source line
    head = r"""\documentclass{article}
\usepackage{amsmath}\usepackage{fontspec}\usepackage{unicode-math}
\directlua{luaotfload.add_fallback("mathfb", {"latinmodern-math.otf:mode=base"})}
\setmainfont{Latin Modern Roman}[RawFeature={fallback=mathfb}]
\setmathfont{latinmodern-math.otf}
""" + PRE_MACROS + "\n\\begin{document}\n"
    body_start = head.count("\n") + 1
    (work / "v.tex").write_text(head + "\n".join(lines) + "\n\\end{document}\n", encoding="utf-8")
    subprocess.run(["lualatex", "-interaction=nonstopmode", "-halt-on-error=0", "v.tex"], cwd=work, capture_output=True, timeout=600)
    log = (work / "v.log").read_text(errors="replace") if (work / "v.log").exists() else ""
    bad = set()
    for m in re.finditer(r"^! (.*)\n(?:.*\n)*?l\.(\d+) ", log, re.M):
        ln = int(m.group(2))
        idx = ln - body_start
        if 0 <= idx < len(fl):
            bad.add(fl[idx])
    # cleanup
    for f in work.iterdir():
        f.unlink()
    work.rmdir()
    return bad
