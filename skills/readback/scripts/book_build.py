#!/usr/bin/env python3
"""Assemble the book of a workspace: the built notes in the order of the argument, as one PDF.

    rb.py book [--dir DIR] [--name NAME] [--front FILE[=TITLE] ...] [--after-contents FILE[=TITLE] ...]
               [--back FILE[=TITLE] ...] [--preamble FILE] [--titlepage FILE] [--no-pdf] [--strict-notes]
               [--no-checks] [--chapters]
    (or: python3 book_build.py [WORKSPACE] [same options])

What it does (references/book.md has the long version):

* the chapters and the order of the notes are `book_outline.outline(ws)` (readback.json "book", else one chapter per
  unit); a unit shows as a line of its chapter's opener, with its state by the one rule of `rb.py status`, and a unit
  without a built note is listed in grey, with its true state;
* every built note is included by pdfpages, unchanged, with `newpax` restoring each of its links, so that a link of a
  note works in the book; the page numbers are continuous: the book's number is stamped over the note's own "k / n",
  the note's own number moves to the corner as "note p. k/n", and the PDF page labels equal the printed numbers;
* the front matter (title page, summary, contents, overview) and the back matter are files the writer provides
  (hooks, below); every count is a macro of generated/rb-counts.tex, computed here, never typed;
* afterwards the book is checked: every link of every note, link by link (needs pypdf), the page labels against the
  printed numbers (pdftotext), the page counts; the result is <dir>/<name>-report.json.

Files in DIR (default `book`), all optional; the generated ones are in DIR/generated/:

    book.json            {"title", "name", "preamble", "macros": [...], "titlepage", "titlebox", "front": [{"file","title"}],
                          "after_contents": [...], "back": [...], "hooks": "hooks.py", "count_prefix", "strict_notes"}
    summary.tex          front matter, before the contents, when no "front" is given (written last, by the writer)
    overview.tex         after the contents, when no "after_contents" is given
    hooks.py             optional Python: pre_build(ctx), unit_facts(ctx, unit_id, row) -> [str], counts(ctx) -> {name: tex}
    preamble.tex         replaces the default design (fonts, colours, hyperref); the macros of book-macros.tex stay

Standard library only; LuaLaTeX with latexmk and the packages pdfpages, newpax, etoolbox, needspace, tcolorbox (TeX Live
has them), poppler for the checks; pypdf, when installed, for the link check.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from book_outline import outline  # noqa: E402

ASSETS = (HERE.parent / "assets" / "book") if (HERE.parent / "assets" / "book").is_dir() else HERE / "book"
STATE_WORDS = {"note": "read: note built, structured proofs checked",
               "proofs": "structured proofs checked by program; note in preparation",
               "dossier": "dossier written, not yet passing its check",
               "unread": "being read"}
TEX_SPECIAL = {"\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "$": r"\$", "&": r"\&", "#": r"\#",
               "^": r"\^{}", "_": r"\_", "%": r"\%", "~": r"\textasciitilde{}"}
DEFAULT_SUMMARY = (r"\emph{The summary is written last, by the writer, in \texttt{summary.tex} of the book's folder: what the "
                   r"artifact proves, how the chapters depend on each other, what is read and what is not. Take every count "
                   r"from \texttt{generated/rb-counts.tex}: this book has \rbNotes{} notes with \rbNotePages{} pages, on "
                   r"\rbUnitsWithNote{} of \rbUnits{} units.}")


def tex(s) -> str:
    return "".join(TEX_SPECIAL.get(ch, ch) for ch in str(s or ""))


def big(n: int) -> str:
    return f"{n:,}".replace(",", "{,}")


def jload(path: Path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


# ------------------------------------------------------------------------------------------------ the workspace's own tool
def load_rb(ws: Path):
    """rb.py of the skill (or of the workspace's tools/): the one rule for the state of a unit. None if it cannot be
    loaded; the book is then built without states and counts of the reading project."""
    for d in (HERE, ws / "tools"):
        if (d / "rb.py").is_file():
            if str(d) not in sys.path:
                sys.path.insert(0, str(d))
            try:
                import rb
                return rb
            except Exception:                                    # noqa: BLE001
                return None
    return None


def layout_tolerant(rb):
    """A note whose only problems are overfull lines (a line that overruns the margin by a few points) counts as built
    for the book: its mathematics passed every gate. The tool's own rule stays strict; the report says so."""
    orig = rb.jload

    def tolerant(path, default=None):
        x = orig(path, default)
        if Path(path).name == "problems.json" and isinstance(x, dict):
            x = dict(x)
            x["problems"] = [p for p in x.get("problems") or [] if "overfull line" not in str(p)]
        return x
    rb.jload = tolerant
    return orig


def eligible_notes(ws: Path, strict: bool) -> tuple[dict, dict]:
    """slug -> (title, pdf) of the notes whose last build reported no problem (strict) or only overfull lines; and
    slug -> why not, for the others."""
    ok, why = {}, {}
    for spec in sorted((ws / "notes").glob("*/spec.json")):
        N = spec.parent
        s, pr, r = jload(spec, {}), jload(N / "problems.json"), jload(N / "reader.json")
        if not isinstance(pr, dict) or not isinstance(r, dict):
            why[N.name] = "never built (no problems.json or reader.json)"
            continue
        probs = [str(x) for x in pr.get("problems") or []]
        layout_only = all("overfull line" in x for x in probs)
        if not pr.get("built", True):
            why[N.name] = "its last build failed"
        elif probs and (strict or not layout_only):
            why[N.name] = f"{len(probs)} problems in its last build: {probs[0][:80]}"
        else:
            pdf = N / str(r.get("pdf", f"{N.name}.pdf"))
            if pdf.is_file():
                ok[N.name] = (s.get("title") or N.name, pdf)
            else:
                why[N.name] = "its PDF is missing"
    return ok, why


def pdf_pages(pdf: Path) -> int:
    """The number of pages of a PDF: pdfinfo (poppler) when it is installed, else pypdf when it is, else a count of the
    page objects in the file (enough for the PDFs that LuaLaTeX writes). Poppler and pypdf stay optional."""
    if shutil.which("pdfinfo"):
        info = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True).stdout
        n = next((l.split()[1] for l in info.splitlines() if l.startswith("Pages:")), None)
        if n is not None:
            return int(n)
    try:
        import pypdf                                        # optional
        return len(pypdf.PdfReader(str(pdf)).pages)
    except Exception:
        pass
    try:
        return len(re.findall(rb"/Type\s*/Page(?![A-Za-z])", pdf.read_bytes()))
    except OSError:
        return 0


# ------------------------------------------------------------------------------------------------ the pieces
def read_config(d: Path, args) -> dict:
    cfg = jload(d / "book.json", {}) or {}

    def entries(key, cli, default_file, default_title):
        out = []
        for x in cfg.get(key) or []:
            out.append({"file": x["file"], "title": x.get("title") or Path(x["file"]).stem.capitalize()})
        for x in cli or []:
            f, _, t = x.partition("=")
            out.append({"file": f, "title": t or Path(f).stem.capitalize()})
        if not out and default_file and (d / default_file).is_file():
            out.append({"file": default_file, "title": default_title})
        return out
    cfg["front"] = entries("front", args.front, "summary.tex", "Summary")
    cfg["after_contents"] = entries("after_contents", args.after_contents, "overview.tex", "Overview of the argument")
    cfg["back"] = entries("back", args.back, None, "")
    for key, cli in (("preamble", args.preamble), ("titlepage", args.titlepage), ("hooks", args.hooks)):
        if cli:
            cfg[key] = cli
    cfg["name"] = args.name or cfg.get("name") or "book"
    if args.strict_notes:
        cfg["strict_notes"] = True
    return cfg


def load_hooks(d: Path, cfg: dict):
    name = cfg.get("hooks") or ("hooks.py" if (d / "hooks.py").is_file() else None)
    if not name:
        return None
    f = d / name
    if not f.is_file():
        sys.exit(f"book: the hooks file {f} is missing")
    spec = importlib.util.spec_from_file_location("book_hooks", f)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def unit_rows(ws: Path, rb, tolerant: bool) -> tuple[dict, dict]:
    """{unit id: (ledger unit, state, check record, covered, named, notes, why)}, and the census totals; empty when the
    workspace has no ledger or no census (every unit is then shown as not read)."""
    if rb is None:
        return {}, {}
    orig = layout_tolerant(rb) if tolerant else None
    try:
        L = rb.ledger(ws)
        cen = rb.jload(ws / "reading" / "census.json") or rb.census(ws)
        idx = rb.decl_index(cen)
        rows = {str(r[0]["id"]): r for r in rb.unit_states(ws, L, idx)}
        return rows, {"L": L, "cen": cen, "idx": idx, "rows": list(rows.values())}
    except (SystemExit, Exception) as exc:                           # noqa: BLE001
        print(f"book: no unit states ({exc}); every unit is shown as not read", file=sys.stderr)
        return {}, {}
    finally:
        if orig is not None:
            rb.jload = orig


def counts_of(ws: Path, ctx: dict, included: dict, cfg_ws: dict) -> dict:
    """The counts of the book (macros \\rb<Name>); the others are hooks'."""
    c = {}
    data = ctx.get("data") or {}
    if data:
        cen, idx, rows, L = data["cen"], data["idx"], data["rows"], data["L"]
        t = cen["totals"]
        checks = [chk.get("counts", {}) for _, _, chk, *_ in rows if isinstance(chk, dict)]
        members = {m for u in L["units"] for m in u["members"]}
        cone = set(cen.get("cone") or [m["module"] for m in cen["modules"]])
        c.update({"Modules": t["modules"], "Lines": t["lines"], "Declarations": t["declarations"], "ConeModules": len(cone),
                  "ConeDeclarations": sum(1 for d in idx.values() if d["module"] in cone), "Sorry": t["sorry"],
                  "AxiomDeclarations": len(t["axioms"]), "Units": len(rows),
                  "UnitsWithNote": sum(1 for r in rows if r[1] == "note"),
                  "UnitsChecked": sum(1 for r in rows if r[1] in ("note", "proofs")),
                  "UnitsDossier": sum(1 for r in rows if r[1] == "dossier"),
                  "UnitsNotRead": sum(1 for r in rows if r[1] == "unread"), "Members": len(members),
                  "InNoUnit": sum(1 for i, d in idx.items() if d["module"] in cone and i not in members),
                  "MemberTheorems": sum(1 for m in members if idx.get(m, {}).get("kind") in ("theorem", "lemma")),
                  "StructuredProofs": sum(x.get("proofs", 0) for x in checks), "Steps": sum(x.get("steps", 0) for x in checks),
                  "LeafSteps": sum(x.get("leaves", 0) for x in checks),
                  "ProofLines": sum(idx[m]["lines"][1] - idx[m]["statement_lines"][1] for m in members
                                    if idx.get(m, {}).get("kind") in ("theorem", "lemma")),
                  "ProofLinesInStructuredProofs": sum(x.get("proof_lines", 0) for x in checks)})
    c["Notes"] = len(included)
    c["NotePages"] = sum(pdf_pages(p) for _, p in included.values())
    return c


# ------------------------------------------------------------------------------------------------ the chapters
def chapters_tex(ws: Path, out: dict, rows: dict, included: dict, hooks, ctx: dict) -> tuple[list[str], dict]:
    """generated/chapters.tex: for every chapter its opener (the units, each with its state) and its notes."""
    ledger_units = {str(u["id"]): u for u in (ctx.get("data") or {}).get("L", {}).get("units", [])}
    counts = {"units": 0, "note": 0, "proofs": 0, "dossier": 0, "unread": 0, "members": 0, "notes": 0}
    lines = []
    for ch in out["chapters"]:
        lines += [f"\\handoutchapter{{{ch['numeral']}}}{{{tex(ch['title'])}}}", "\\begin{unitlist}"]
        for uid in ch["units"]:
            row = rows.get(uid)
            u = row[0] if row else ledger_units.get(uid, {"id": uid, "title": f"Unit {uid}", "members": []})
            st, why = (row[1], row[6]) if row else ("unread", "")
            counts["units"] += 1
            counts[st] += 1
            Dm = jload(ws / "reading" / "units" / uid / "unit.json", {}) or {}
            members = Dm.get("members") if isinstance(Dm, dict) and Dm.get("members") else u.get("members") or []
            counts["members"] += len(members)
            # the title is the dossier's; a unit read in chunks has the dossier of its first chunk
            D = Dm or jload(ws / "reading" / "units" / f"{uid}-a" / "unit.json") or jload(ws / "reading" / "chunks" / f"{uid}-a" / "unit.json") or {}
            facts = [f"{len(members)} declarations"]
            if hooks and hasattr(hooks, "unit_facts"):
                facts += [str(x) for x in hooks.unit_facts(ctx, uid, row) or []]
            utitle = D.get("title") if isinstance(D, dict) and D.get("title") else u.get("title", "") or f"Unit {uid}"
            chunks = sorted(p.name[len(uid) + 1:] for base in ("units", "chunks") for p in (ws / "reading" / base).glob(f"{uid}-*")
                            if re.fullmatch(rf"{re.escape(uid)}-[a-z]", p.name))
            if chunks and st in ("unread", "dossier"):
                done = [x for x in chunks if (ws / "reading" / "units" / f"{uid}-{x}" / "check.json").exists()
                        or (ws / "reading" / "chunks" / f"{uid}-{x}").exists()]
                facts.append(f"read in chunks; started: {', '.join(chunks)}; checked once at least: {', '.join(done) or 'none yet'}")
            words = STATE_WORDS[st] + ("; " + why if why else "")
            lines.append(f"\\unitentry{{{uid}}}{{{tex(utitle)}}}{{{st}}}{{{tex(words)}}}{{{tex(', '.join(facts))}}}")
        lines.append("\\end{unitlist}")
        for slug in ch["notes"]:
            if slug in included:
                title, pdf = included[slug]
                counts["notes"] += 1
                rel = Path(os.path.relpath(pdf, ws / out["dir"]))
                lines.append(f"\\includenote{{{rel.as_posix()}}}{{{tex(title)}}}{{note:{slug}}}")
    return lines, counts


def item_tex(e: dict, clearpage_after: bool, clearpage_before: bool) -> str:
    t = tex(e["title"])
    return ("\\clearpage\n" if clearpage_before else "") + \
        f"\\phantomsection\\addcontentsline{{toc}}{{section}}{{{t}}}\n{{\\sffamily\\bfseries\\LARGE\\color{{ink}} {t}\\par}}\\vspace{{0.8em}}\n" \
        f"\\input{{{e['file']}}}\n" + ("\\clearpage\n" if clearpage_after else "")


DEFAULT_BOX = (r"\textbf{What this is, and what it is not.} This book reads a compiled formal text back into mathematics, "
               r"from the final statements down, in the order of the argument: each part of the formal text is rewritten as "
               r"mathematics from structured proofs that a program compared with the Lean source line by line. What the "
               r"authors of the formal text announce is a \emph{claim} about that text; this book reports what was read and "
               r"checked, in which depth, and says so where a chapter rests on a part not yet read. It does not say more than "
               r"its chapters establish.")


def titlepage_tex(ws: Path, d: Path, cfg: dict, title: str, ws_cfg: dict) -> str:
    """The title page (the titlepage environment): the file of book.json "titlepage" when given, else a default with
    the box of book.json "titlebox" (a file) or the default box."""
    if cfg.get("titlepage"):
        return (d / cfg["titlepage"]).read_text(encoding="utf-8")
    box = (d / cfg["titlebox"]).read_text(encoding="utf-8") if cfg.get("titlebox") else DEFAULT_BOX
    return "\n".join([
        r"\begin{titlepage}", r"\vspace*{18mm}",
        r"{\sffamily\color{muted} \rbName{} \textperiodcentered{} commit \texttt{\rbPinShort}}\par", r"\vspace{6mm}",
        r"{\sffamily\bfseries\fontsize{26}{31}\selectfont\color{ink} %s\par}" % tex(title), r"\vspace{5mm}",
        r"{\Large Working draft of \today\par}", r"\vspace{12mm}",
        r"\begin{tcolorbox}[colback=boxbg,colframe=accent,boxrule=0.6pt,arc=2pt,left=4mm,right=4mm,top=3mm,bottom=3mm]",
        box, r"\end{tcolorbox}", r"\vspace{6mm}",
        r"\textbf{State of the reading.} The argument is divided into \rbChapterUnits{} units in %d chapters (\rbChapterMembers{} "
        r"declarations). Units read (note built, structured proofs checked): \rbChapterUnitsNote{}. Structured proofs checked by "
        r"program, note in preparation: \rbChapterUnitsProofs{}. Dossier written, not yet passing its check: \rbChapterUnitsDossier{}. "
        r"Not read yet: \rbChapterUnitsUnread{}. This book has \rbNotes{} notes on \rbNotePages{} pages." % cfg["_chapters"],
        r"\vfill", r"{\small\color{muted} Method: Readback. Every count in this book is computed from the workspace at build time.}",
        r"\end{titlepage}", ""])


# ------------------------------------------------------------------------------------------------ the build
def build(ws: Path, a) -> int:
    d = ws / a.dir
    d.mkdir(parents=True, exist_ok=True)
    cfg = read_config(d, a)
    name = cfg["name"]
    rb = load_rb(ws)
    ws_cfg = jload(ws / "readback.json", {}) or {}
    out = outline(ws)
    out["dir"] = a.dir
    if cfg.get("title"):
        out["title"] = cfg["title"]
    title = out["title"] or ws_cfg.get("name") or "Book"
    strict = bool(cfg.get("strict_notes"))
    included, why = eligible_notes(ws, strict)
    in_chapters = {s for ch in out["chapters"] for s in ch["notes"]}
    outside = sorted(set(included) - in_chapters)
    hooks = load_hooks(d, cfg)
    rows, data = unit_rows(ws, rb, tolerant=not strict)
    ctx = {"ws": ws, "dir": d, "cfg": cfg, "outline": out, "included": included, "rows": rows, "data": data, "rb": rb,
           "ws_config": ws_cfg}
    if hooks and hasattr(hooks, "pre_build"):
        hooks.pre_build(ctx)
    G = d / "generated"
    G.mkdir(exist_ok=True)
    # 1. the chapters
    lines, ucount = chapters_tex(ws, out, rows, included, hooks, ctx)
    (G / "chapters.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")
    # 2. the counts
    counts = counts_of(ws, ctx, included, ws_cfg)
    counts.setdefault("Units", ucount["units"])
    counts["UnitsProofsOnly"] = counts.get("UnitsChecked", 0) - counts.get("UnitsWithNote", 0) if data else ucount["proofs"]
    for k, v in (("UnitsWithNote", ucount["note"]), ("UnitsNotRead", ucount["unread"]), ("UnitsDossier", ucount["dossier"])):
        counts.setdefault(k, v)
    counts.update({"ChapterUnits": ucount["units"], "ChapterUnitsNote": ucount["note"], "ChapterUnitsProofs": ucount["proofs"],
                   "ChapterUnitsDossier": ucount["dossier"], "ChapterUnitsUnread": ucount["unread"],
                   "ChapterMembers": ucount["members"]})
    art = ws_cfg.get("artifact") or {}
    pin = str(art.get("commit") or "")
    macros = [f"\\newcommand{{\\rb{k}}}{{{big(v)}}}" for k, v in counts.items()]
    macros += [f"\\newcommand{{\\rbPin}}{{{pin}}}", f"\\newcommand{{\\rbPinShort}}{{{pin[:7]}}}",
               f"\\newcommand{{\\rbName}}{{{tex(ws_cfg.get('name', ''))}}}", f"\\newcommand{{\\rbChapters}}{{{len(out['chapters'])}}}"]
    if hooks and hasattr(hooks, "counts"):
        macros += [f"\\newcommand{{\\{k}}}{{{v}}}" for k, v in (hooks.counts(ctx) or {}).items()]
    (G / "rb-counts.tex").write_text("% generated by book_build.py from the records of the workspace; do not edit. Use these in the text.\n"
                                     + "\n".join(macros) + "\n", encoding="utf-8")
    # 3. the design and the macros (copies, so that the folder is self-contained for latexmk and for the editions)
    pre = cfg.get("preamble")
    if not pre:
        shutil.copyfile(ASSETS / "book-design.tex", G / "book-design.tex")
    shutil.copyfile(ASSETS / "book-macros.tex", G / "book-macros.tex")
    stack = ["% generated by book_build.py: the preamble of the book, which the editions of the reading input too",
             f"\\input{{{pre or 'generated/book-design.tex'}}}", "\\input{generated/rb-counts.tex}", "\\input{generated/book-macros.tex}"]
    stack += [f"\\input{{{m}}}" for m in cfg.get("macros") or []]
    (G / "preamble-stack.tex").write_text("\n".join(stack) + "\n", encoding="utf-8")
    # 4. title page, main file
    cfg["_chapters"] = len(out["chapters"])
    (G / "titlepage.tex").write_text(titlepage_tex(ws, d, cfg, title, ws_cfg), encoding="utf-8")
    body = ["\\input{generated/titlepage.tex}", ""]
    if not any(e["file"] == "summary.tex" for e in cfg["front"]) and not cfg["front"]:
        (G / "summary-default.tex").write_text(DEFAULT_SUMMARY + "\n", encoding="utf-8")
        cfg["front"] = [{"file": "generated/summary-default.tex", "title": "Summary"}]
    for e in cfg["front"]:
        body.append(item_tex(e, True, False))
    body += ["\\tableofcontents", "\\clearpage", ""]
    for e in cfg["after_contents"]:
        body.append(item_tex(e, False, False))
    body += ["\\input{generated/chapters.tex}", ""]
    for e in cfg["back"]:
        body.append(item_tex(e, False, True))
    main_tex = [f"% !TEX program = lualatex\n% generated by book_build.py (rb.py book): do not edit; the front and back matter are the files named in book.json",
                "\\DocumentMetadata{lang=en-US}", "\\documentclass[11pt,a4paper]{article}", "\\input{generated/preamble-stack.tex}",
                "\\hypersetup{pdftitle={%s}}" % title.replace("}", ""), "\\begin{document}", *body, "\\end{document}", ""]
    (d / f"{name}.tex").write_text("\n".join(main_tex), encoding="utf-8")
    skipped = {s: w for s, w in why.items()}
    print(f"book: {ucount['units']} units in {len(out['chapters'])} chapters ({ucount['note']} read, {ucount['proofs']} with checked "
          f"proofs, {ucount['dossier']} with a dossier, {ucount['unread']} not read); {ucount['notes']} notes included"
          + (f"; {len(skipped)} notes not built are left out" if skipped else ""))
    for s in outside:
        print(f"  warning: the built note {s} is in no chapter (readback.json \"book\"): it is not in the book")
    for s, w in skipped.items():
        print(f"  left out: {s}: {w}")
    report = {"schema": "readback/book/1", "built": time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime()), "name": name,
              "outline_source": out["source"], "units": ucount, "notes_included": sorted(included),
              "notes_left_out": skipped, "notes_in_no_chapter": outside, "layout_tolerant": not strict,
              "counts": counts}
    if a.no_pdf:
        (d / f"{name}-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        return 0
    if not (shutil.which("latexmk") and shutil.which("lualatex")):
        print("book: latexmk or lualatex is not installed; the sources are written, the PDF is not built", file=sys.stderr)
        return 1
    free = shutil.disk_usage(ws).free / 2**30
    if free < 1.0:
        sys.exit(f"book: {free:.1f} GiB free; nothing built")
    t0 = time.time()
    r = subprocess.run(["latexmk", "-lualatex", "-interaction=nonstopmode", "-halt-on-error", f"{name}.tex"], cwd=d,
                       capture_output=True, text=True)
    logf = d / f"{name}.log"
    log = logf.read_text(encoding="utf-8", errors="replace") if logf.exists() else r.stdout[-3000:]
    bad = re.findall(r"^! .*$", log, re.M) + re.findall(r"Missing character: .*$", log, re.M)[:5]
    undef = sorted(set(re.findall(r"LaTeX Warning: (?:Reference|Citation) `([^']+)'", log)))
    report["seconds"] = round(time.time() - t0, 1)
    report["latex_problems"] = bad[:8] + ([f"{len(undef)} undefined references: {', '.join(undef[:5])}"] if undef else [])
    pdf = d / f"{name}.pdf"
    if r.returncode != 0 and (bad or not pdf.is_file()):
        print(f"book: LaTeX failed\n  " + "\n  ".join(bad[:8] or [r.stdout[-1200:]]))
        (d / f"{name}-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        return 1
    if r.returncode != 0:                                        # no error, a PDF, and latexmk still unhappy
        report["latexmk"] = "did not settle: " + (r.stdout.strip().splitlines() or [""])[-1][:120]
        report["latex_problems"].append("latexmk did not reach a stable run (is another LaTeX job using the same font cache?); "
                                        "the PDF may need one more run: rb.py book again")
        print("book: " + report["latex_problems"][-1])
    report["pages"] = pdf_pages(pdf)
    report["note_pages"] = counts["NotePages"]
    print(f"book: {pdf.relative_to(ws)}: {report['pages']} pages ({counts['NotePages']} of notes) in {report['seconds']} s"
          + (f"; {len(report['latex_problems'])} LaTeX problems" if report["latex_problems"] else ""))
    if not a.no_checks:
        report.update(check_pdf(pdf, {s: p for s, (_, p) in included.items()}))
    if a.chapters:
        try:
            import book_links
            report["chapters"] = book_links.cut_chapters(pdf, d / f"{name}-chapters", title)
            print(f"book: {len(report['chapters'])} chapter PDFs in {(d / (name + '-chapters')).relative_to(ws)}/")
        except ImportError:
            print("book: pypdf is not installed: no chapter PDFs")
        except Exception as exc:                                 # noqa: BLE001
            report["chapters"] = f"FAILED: {exc}"
            print(f"book: the chapters could not be cut: {exc}")
    (d / f"{name}-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0 if not report["latex_problems"] and report.get("links_ok", True) and report.get("labels_ok", True) else 1


def check_pdf(pdf: Path, notes: dict) -> dict:
    """The link check of every included note and the page labels; both need pypdf (otherwise reported as not run)."""
    res: dict = {}
    try:
        import pypdf  # noqa: F401
    except ImportError:
        print("book: pypdf is not installed: the link check and the check of the page labels were not run (pip install pypdf)")
        return {"links": "not run (pypdf is not installed)", "labels": "not run (pypdf is not installed)"}
    import book_links
    try:
        res["links"] = book_links.check_note_links(pdf, notes)
        res["links_ok"] = True
        print("book: links " + json.dumps(res["links"]))
    except Exception as exc:                                     # noqa: BLE001  (the check raises on the first fault)
        res["links"], res["links_ok"] = f"FAILED: {exc}", False
        print(f"book: the link check FAILED: {exc}")
    res["page_labels"] = book_links.check_page_labels(pdf)
    pl = res["page_labels"]
    res["labels_ok"] = pl["labels_equal_index"] and not pl["printed_other"]
    print(f"book: page labels equal the page numbers: {pl['labels_equal_index']}; the printed number is the page's on "
          f"{pl['printed_equal_label']} of {pl['pages']} pages, none printed on {pl['printed_none_found']}"
          f"{' ' + str(pl['printed_none_pages']) if pl['printed_none_found'] else ''}, another number on {pl['printed_other']}")
    return res


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="rb.py book", description=__doc__.split("\n\n")[0])
    ap.add_argument("workspace", nargs="?", help="the workspace (default: the one around the current folder)")
    ap.add_argument("--dir", default="book", help="the book's folder, relative to the workspace (default: book)")
    ap.add_argument("--name", help="name of the PDF without extension (default: book.json \"name\", else book)")
    ap.add_argument("--front", action="append", metavar="FILE[=TITLE]", help="a file of the front matter, before the contents (repeatable)")
    ap.add_argument("--after-contents", action="append", metavar="FILE[=TITLE]", help="a file placed after the contents (repeatable)")
    ap.add_argument("--back", action="append", metavar="FILE[=TITLE]", help="a file of the back matter (repeatable)")
    ap.add_argument("--preamble", metavar="FILE", help="replace the default design (fonts, colours) by this file of the folder")
    ap.add_argument("--titlepage", metavar="FILE", help="a file with the titlepage environment, instead of the generated one")
    ap.add_argument("--hooks", metavar="FILE", help="a Python file with pre_build / unit_facts / counts")
    ap.add_argument("--no-pdf", action="store_true", help="write the generated files, do not run LaTeX")
    ap.add_argument("--no-checks", action="store_true", help="do not check the links and the page labels afterwards")
    ap.add_argument("--chapters", action="store_true", help="also cut the book at the top level of its outline: <name>-chapters/ (needs pypdf)")
    ap.add_argument("--strict-notes", action="store_true", help="a note with an overfull line is not built (default: it counts)")
    a = ap.parse_args(argv)
    if a.workspace:
        ws = Path(a.workspace).resolve()
    else:
        sys.path.insert(0, str(HERE))
        import rb
        ws = rb.find_ws()
    return build(ws, a)


if __name__ == "__main__":
    sys.exit(main())
