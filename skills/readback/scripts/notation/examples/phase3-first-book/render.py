"""Typeset letter-table.json as letter-table.tex (part 1: the building blocks)."""
import json, re, collections, sys
from common import *
import tex as T
from tex import fm, esc, tt, mixed

def fmt(n):
    return "{:,}".format(n) if isinstance(n, int) else str(n)

PRE = r"""\documentclass[10pt,a4paper]{article}
\usepackage[a4paper,left=17mm,right=17mm,top=19mm,bottom=19mm]{geometry}
\usepackage{amsmath}
\usepackage{fontspec}
\usepackage{unicode-math}
\directlua{luaotfload.add_fallback("mathfb", {"latinmodern-math.otf:mode=base"})}
\setmainfont{Latin Modern Roman}[RawFeature={fallback=mathfb}]
\setmonofont{Latin Modern Mono}[Scale=0.86,RawFeature={fallback=mathfb}]
\setmathfont{latinmodern-math.otf}
\usepackage{longtable,booktabs,array,xcolor,enumitem,fancyhdr}
\usepackage[hidelinks,bookmarksnumbered]{hyperref}
""" + T.PRE_MACROS + r"""
\setlength{\parindent}{0pt}\setlength{\parskip}{3pt}
\setlength{\LTpre}{3pt}\setlength{\LTpost}{3pt}
\renewcommand{\arraystretch}{1.12}
\setcounter{secnumdepth}{2}
\pagestyle{fancy}\fancyhf{}\fancyhead[L]{\small Letter table of the light edition (phase 3)}\fancyhead[R]{\small\leftmark}\fancyfoot[C]{\small\thepage}
\renewcommand{\headrulewidth}{0.3pt}
\newcommand{\defl}{\textcolor{red!60!black}{[default]}}
\newcommand{\cv}[1]{\textbf{#1}}
\newcommand{\sm}[1]{{\footnotesize #1}}
\newcommand{\sx}[1]{{\scriptsize #1}}
\setlist{nosep,leftmargin=1.2em}
\newcommand{\mysec}[1]{\clearpage\section*{#1}\addcontentsline{toc}{section}{#1}}
\begin{document}
"""

def glyphs(s):
    if s is None:
        return ""
    s = str(s)
    if s.startswith("("):
        return r"\sx{%s}" % esc(s)
    parts = [p.strip() for p in re.split(r",\s*(?![^{}]*\})", s) if p.strip()]
    return ", ".join(fm(p) for p in parts)

def notes_short(ns, maxn=3):
    ns = list(dict.fromkeys(ns))
    if len(ns) <= maxn:
        return ", ".join(tt(n) for n in ns)
    return "%d notes: " % len(ns) + ", ".join(tt(n) for n in ns)

def lean_cell(lf):
    if lf.get("lean"):
        ar = lf.get("lean_arity")
        return tt(lf["lean"]) + (r" \sx{(%s arg.)}" % ar if ar is not None else "")
    if lf.get("macro"):
        return r"\sx{note macro }" + tt(str(lf["macro"]))
    return r"\sx{no declaration}"

def args_cell(lf):
    fa = lf.get("full_arity")
    if fa is None and lf.get("full_args") is not None:
        fa = len(lf["full_args"])
    if fa is None:
        m = re.findall(r"#(\d)", lf.get("full") or "")
        if m:
            fa = max(map(int, m))
    d = lf.get("dropped")
    dn = len(d) if isinstance(d, list) else None
    if fa is None:
        return r"\sx{--}"
    if dn is None:
        return r"\sx{%d$\to$?}" % fa
    return r"\sx{%d$\to$%d}" % (fa, fa - dn)

def light_table(c, maxrows=12):
    lfs = list(c["light_forms"])
    lfs.sort(key=lambda lf: -(lf.get("removed") or 0))
    show = lfs[:maxrows]
    out = [r"\begin{longtable}{@{}p{3.1cm}p{4.5cm}p{3.5cm}p{1.1cm}p{1.1cm}p{2.9cm}@{}}",
           r"\toprule \sm{light form} & \sm{full form (every argument)} & \sm{Lean} & \sm{args} & \sm{removed} & \sm{status} \\ \midrule \endhead"]
    for lf in show:
        st = lf["status"]
        extra = ""
        if lf.get("decision"):
            st = lf["decision"]
        if lf.get("withheld_notes"):
            extra = r" \sx{withheld in: %s}" % ", ".join(esc(n) for n in lf["withheld_notes"])
        if lf.get("remark"):
            rm = lf["remark"]
            if st == "refused" and rm.startswith("refused: "):
                rm = rm[len("refused: "):]
            extra += r" \sx{%s}" % mixed(rm)
        rem = lf.get("removed")
        out.append(r"%s & %s & %s & %s & %s & \sx{%s}%s \\" % (fm(lf["light"]), fm(lf["full"]), lean_cell(lf), args_cell(lf), "--" if rem is None else fmt(rem), mixed(st), extra))
    out.append(r"\bottomrule\end{longtable}")
    more = len(lfs) - len(show)
    return "\n".join(out) + (r"\par\sx{%d more light forms of this convention are in the JSON (conventions[].light\_forms).}" % more if more > 0 else "")

def conv_block(c):
    o = []
    kind = {"drops_arguments": "light edition: drops arguments", "meaning_only": "fixes letters and meanings", "abbreviation_only": "abbreviation"}[c["kind"]]
    title = c.get("name") or ""
    o.append(r"\subsubsection*{\cv{Convention %s}%s \hfill \sm{(proposal %s; %s)}}" % (esc(c["id"]), (" --- " + mixed(title)) if title else "", esc(c["proposal_id"]), kind))
    o.append(r"\begin{tabular}{@{}p{1.6cm}p{15.2cm}@{}}")
    scope = c.get("where") or c.get("level") or ""
    nl = notes_short(c["notes"], 14) if len(c["notes"]) < 14 else "%d notes" % len(c["notes"])
    o.append(r"\sm{scope} & \sm{%s; notes: %s} \\" % (mixed(scope), nl))
    if c["fixes"]:
        o.append(r"\sm{fixes} & \sm{%s} \\" % ", ".join(mixed(str(f)) for f in c["fixes"] if f))
    cnt = []
    if c["kind"] == "drops_arguments":
        cnt.append("removed in the proposal %s" % fmt(c["removed_proposal"]))
        cnt.append("firm %s" % fmt(c["firm"]))
        if c["conditional"]: cnt.append("conditional %s" % fmt(c["conditional"]))
        if c["optional"]: cnt.append("optional (not adopted) %s" % fmt(c["optional"]))
        if c["upper_bound"]: cnt.append("upper bound %s" % fmt(c["upper_bound"]))
        if c["withdrawn"]: cnt.append("withdrawn by decision 4: %s" % fmt(c["withdrawn"]))
        if c.get("withheld_head"): cnt.append("head renames not made: %d" % c["withheld_head"])
        if c.get("withheld_default"): cnt.append("withheld by the check (D15): %d" % c["withheld_default"])
        if c.get("exceptions"): cnt.append("exceptions keeping the full form: %s" % fmt(c["exceptions"]))
        o.append(r"\sm{arguments} & \sm{%s} \\" % esc("; ".join(cnt)))
    o.append(r"\end{tabular}")
    sent = c.get("sentence")
    if sent:
        o.append(r"\par\sm{\textit{Sentence of the proposal:} %s}" % mixed(sent))
    for e in c.get("edits", []):
        o.append(r"\par\sm{\textit{Edit by the decisions:} %s}" % mixed(e))
    if c.get("status_note"):
        o.append(r"\par\sm{\textit{Status:} %s}" % mixed(c["status_note"]))
    if c.get("exception_rule"):
        o.append(r"\par\sm{\textit{Exceptions:} %s}" % mixed(c["exception_rule"]))
    if c["light_forms"]:
        o.append(light_table(c))
    return "\n".join(o)

STYLE_NAME = {"bf": "bold", "sf": "sans-serif", "fr": "fraktur", "cal": "script", "bs": "bold Greek", "bb": "blackboard", "pl": "plain"}
STY_CMD = {"bf": "mathbf", "sf": "mathsf", "fr": "mathfrak", "cal": "mathcal", "bb": "mathbb"}
ALPH_RULE = {
  "V": r"bold Latin and Greek for points, bases and the Weil element; fraktur for norms and injections; word symbols ($\mathrm{hm}$, $\mathrm{lg}$); pool letters $u,v,\delta,\varphi$ declared locally",
  "VI": r"fraktur $\mathfrak{g},\mathfrak{k},\mathfrak{w},\mathfrak{j}$ (unused elsewhere in the handout); pool letters of the tail rule declared locally; $\mathsf{K}$ (compact open subgroup) is shared with Chapter V and listed among the handout-wide letters",
  "VII": r"bold Latin and Greek for matrices, points and vectors; fraktur only where bold is taken; sans-serif is left to Chapter VIII",
  "VIII": r"sans-serif; fraktur and script only where sans-serif is a letter of the note",
  "I": r"plain letters, declared in the note (no fresh style)", "II": r"plain letters, declared in the note (no fresh style)",
  "III": r"plain letters with a subscript $0$ or a prime, declared in the note (no fresh style)", "IV": "no rename"}

def alphabet_block(ch, t):
    cl = t["checks"]["no_glyph_in_two_alphabets"]["alphabets"].get(ch, [])
    by = collections.defaultdict(list)
    for g in cl:
        st, b = g.split(":", 1)
        by[st].append(b)
    o = [r"\subsection*{Alphabet for fresh letters, Chapter %s}" % ch]
    o.append(r"\sm{Rule: %s.}" % ALPH_RULE.get(ch, ""))
    if by:
        parts = []
        for st in ["bf", "bs", "sf", "fr", "cal", "bb"]:
            if st in by:
                letters = sorted(by[st])
                items = []
                for b in letters:
                    if st == "bs" or b.startswith("\\"):
                        items.append(fm(r"\boldsymbol{%s}" % b))
                    else:
                        items.append(fm(r"\%s{%s}" % (STY_CMD[st], b)))
                parts.append("%s: %s" % (STYLE_NAME[st], ", ".join(items)))
        o.append(r"\par\sm{Glyph classes of the alphabet in use (%d; a class is a letter in a style, with or without prime or index): %s.}" % (len(cl), "; ".join(parts)))
    return "\n".join(o)

def alphabet_table(t):
    o = [r"\subsection*{Table of the chapter alphabets (Convention 0.9)}"]
    o.append(r"\sm{Each chapter draws its fresh letters from one alphabet, a set of glyph classes (a letter in a style, with or without prime or index). The alphabets are pairwise disjoint (check 2). Plain letters introduced by a rename are pool letters, declared in their note, and belong to no alphabet.}")
    o.append(r"\begin{longtable}{@{}p{1.0cm}p{6.5cm}p{9.3cm}@{}}")
    o.append(r"\toprule \sx{chapter} & \sx{rule} & \sx{glyph classes in use} \\ \midrule \endhead")
    for ch in CHAPTERS:
        cl = t["checks"]["no_glyph_in_two_alphabets"]["alphabets"].get(ch, [])
        by = collections.defaultdict(list)
        for g in cl:
            st, b = g.split(":", 1)
            by[st].append(b)
        parts = []
        for st in ["bf", "bs", "sf", "fr", "cal", "bb"]:
            if st in by:
                parts.append("%s: %s" % (STYLE_NAME[st], ", ".join(fm((r"\boldsymbol{%s}" % b) if (st == "bs" or b.startswith("\\")) else (r"\%s{%s}" % (STY_CMD[st], b))) for b in sorted(by[st]))))
        o.append(r"%s & \sx{%s} & \sx{%s} \\" % (ch, mixed(ALPH_RULE.get(ch, "")), "; ".join(parts) or "--"))
    o.append(r"\bottomrule\end{longtable}")
    return "\n".join(o)

def rename_table(ch, t):
    rs = list(t["chapters"][ch]["renames"])
    if not rs:
        return r"\par\sm{No rename.}"
    o = [(r"\subsection*{Renames, Chapter %s: old letter $\to$ new letter}" % ch) if ch != "0" else r"\subsection*{Renames in the overview}"]
    o.append(r"\begin{longtable}{@{}p{0.9cm}p{4.3cm}p{3.1cm}p{4.9cm}p{1.1cm}p{1.2cm}@{}}")
    o.append(r"\toprule \sx{id} & \sx{old $\to$ new, meaning moved} & \sx{notes} & \sx{reason} & \sx{uses} & \sx{edition} \\ \midrule \endhead")
    for r in rs:
        new = r["new"]
        newx = glyphs(new)
        prop = ""
        if r.get("new_proposed") and r["new_proposed"] != r["new"] and not r.get("pkg") and not new.startswith("("):
            prop = r" \sx{(proposed: %s)}" % glyphs(r["new_proposed"])
        flag = ""
        if r.get("default"): flag += r" \defl"
        if r.get("status") == "scope": flag += r" \sx{declared locally: no free glyph in the alphabet}"
        if r.get("pkg"): flag += r" \sx{[decision 4]}"
        u = r.get("uses")
        usestr = "--" if (u is None or u == 0) else fmt(u)
        why = r["reason"]
        why = why if len(why) < 240 else why[:237] + "..."
        meaning = r.get("meaning", "") or ""
        meaning = meaning if len(meaning) < 110 else meaning[:107] + "..."
        o.append(r"\sx{%s} & \sm{%s $\to$ %s}%s \newline \sx{%s} & \sx{%s} & \sx{%s%s} & \sx{%s} & \sx{%s} \\" % (
            r["id"], glyphs(r["old"]), newx, prop, mixed(meaning), notes_short(r["notes"], 2), mixed(why), flag, usestr, r.get("edition", "both")))
    o.append(r"\bottomrule\end{longtable}")
    return "\n".join(o)

def local_block(ch, t):
    items = [i for i in t["local_letters"]["in_note_items"] if i["chapter"] == ch]
    gl = [i for i in t["local_letters"]["global_letter_reuse"] if i["chapter"] == ch]
    o = [r"\subsection*{Local letters with declared scopes, Chapter %s}" % ch]
    dec = [i for i in items if i["res"] == "declared"]
    o.append(r"\sm{%d letters with a second meaning in one note (phase 1, invariant I4): %d resolved by a rename above or by the tail rule, %d declared with the scope listed below, %d false positives of phase 1, %d withheld light forms, %d to be declared at the place of use (default D15).}" % (
        len(items), sum(1 for i in items if i["res"] == "renamed"), len(dec), sum(1 for i in items if i["res"] == "false positive"), sum(1 for i in items if i["res"] == "withheld"), sum(1 for i in items if i["res"] == "default")))
    if dec:
        o.append(r"\begin{longtable}{@{}p{3.2cm}p{1.2cm}p{5.4cm}p{5.0cm}p{1.6cm}@{}}")
        o.append(r"\toprule \sx{note} & \sx{letter} & \sx{other meaning} & \sx{declared scope} & \sx{source} \\ \midrule \endhead")
        for i in dec:
            mean = "; ".join(i["meanings"][:2])
            mean = mean if len(mean) < 120 else mean[:117] + "..."
            sc = i.get("scope") or ""
            sc = sc if len(sc) < 150 else sc[:147] + "..."
            o.append(r"\sx{%s} & %s & \sx{%s} & \sx{%s} & \sx{%s} \\" % (esc(i["note"]), fm(i["letter"]), mixed(mean), mixed(sc), esc(i.get("by", ""))))
        o.append(r"\bottomrule\end{longtable}")
    dflt = collections.defaultdict(list)
    for i in items:
        if i["res"] == "default":
            dflt[i["note"]].append(i["letter"])
    if dflt:
        o.append(r"\par\sm{\textit{To be declared at the place of use} (default D15; the letter keeps its first meaning in the note and the second one is declared where it is introduced): " +
                 "; ".join("%s: %s" % (esc(n), ", ".join(fm(l) for l in dict.fromkeys(ls))) for n, ls in dflt.items()) + ".}")
    if gl:
        byl = collections.defaultdict(lambda: collections.defaultdict(list))
        for g in gl:
            byl[g["letter"]][g["res"]].append(g["note"])
        o.append(r"\par\sm{\textit{Handout-wide letters with another meaning in a note of this chapter} (decision 2):}")
        o.append(r"\begin{longtable}{@{}p{1.2cm}p{4.5cm}p{5.6cm}p{5.5cm}@{}}")
        o.append(r"\toprule \sx{letter} & \sx{renamed, same meaning, or light form withheld} & \sx{declared locally} & \sx{to be declared at the place of use (D15)} \\ \midrule \endhead")
        for l, d in byl.items():
            ren = d.get("renamed", []) + d.get("withheld", []) + d.get("same meaning", []) + d.get("false positive", [])
            dl = d.get("declared", [])
            df = d.get("default", [])
            o.append(r"%s & \sx{%s} & \sx{%s} & \sx{%s} \\" % (fm(l), ", ".join(esc(x) for x in ren) or "--", ", ".join(esc(x) for x in dl) or "--", ", ".join(esc(x) for x in df) or "--"))
        o.append(r"\bottomrule\end{longtable}")
    return "\n".join(o)

def pointer_block(t):
    o = [r"\mysec{(c) Forward pointers: the notes of unit 148 (decision 3)}", r"\markboth{(c) forward pointers}{}"]
    fp = t["forward_pointers"]
    o.append(r"The text graph of the definitions has one cycle of %d symbols, held together by %d forward mentions (a definition names a symbol that is set later in reading order; source: \texttt{VI.json}, \texttt{cycles[0]}, computed on \texttt{dag.json}). Decision 3 breaks it by a short opening paragraph in each note that has such mentions; the theorem stays first. For each note the list is the symbols it takes from \emph{later notes}, which is the paragraph to write. Symbols set later in the \emph{same} note, or whose primary site in the graph is earlier than the note, are listed after the table: they need a reference to a section, not a pointer to a note. The links of the browsable proof are made from the anchors of \texttt{dag.json}; here each symbol carries the statement that sets it and its page." % (fp["cycle_size"], fp["forward_edges"]))
    for slug, d in fp["notes"].items():
        o.append(r"\subsection*{%s (%s, unit %s)}" % (esc(slug), esc(d["abbr"]), d["unit"]))
        o.append(r"\sm{%d forward-source symbols; %d forward mentions in the proposal; symbols taken from later notes: %d; set later in the same note: %d; other: %d.}" % (d["forward_sources"], d["forward_mentions_proposal"], len(d["symbols_from_later_notes"]), len(d["symbols_later_in_same_note"]), len(d["symbols_unplaced"])))
        if d["symbols_from_later_notes"]:
            names = sorted({s["set_at"]["doc"] for s in d["symbols_from_later_notes"]}, key=lambda n: DOC[n]["pos"])
            o.append(r"\par\sm{\textit{Paragraph to write at the head of the note:} ``The symbols of the table below are set in later notes (%s); they are used here before their definition, and each is recalled with its form where it first appears. The statement that sets it is cited in the last column.''}" % ", ".join(esc(n) for n in names))
            o.append(r"\begin{longtable}{@{}p{4.1cm}p{4.2cm}p{4.2cm}p{1.3cm}p{2.9cm}@{}}")
            o.append(r"\toprule \sx{symbol} & \sx{Lean} & \sx{set in} & \sx{number} & \sx{page} \\ \midrule \endhead")
            for s in d["symbols_from_later_notes"]:
                sa = s["set_at"]
                o.append(r"%s & \sx{%s} & \sx{%s} & \sx{%s} & \sx{%s} \\" % (fm(s["tex"] or s["symbol"]), tt(s["lean"]) if s["lean"] else "--", esc(sa["doc"]) + (", " + esc(sa["section"]) if sa.get("section") else ""),
                                                                           esc(sa["number"] or "line %s" % sa["line"]), "p. %s (handout %s)" % (sa["page"], sa["handout_page"])))
            o.append(r"\bottomrule\end{longtable}")
        else:
            o.append(r"\par\sm{No symbol is taken from a later note: no pointer to a note is needed.}")
        rest = d["symbols_later_in_same_note"] + d["symbols_unplaced"]
        if rest:
            o.append(r"\par\sx{Same note, or primary site earlier than the note (a reference to the section is enough): " + "; ".join("%s (%s)" % (fm(s["tex"] or s["symbol"]), (esc(s["set_at"]["doc"]) + " line %s" % s["set_at"]["line"]) if s["set_at"] else "?") for s in rest) + r".}")
    return "\n".join(o)
