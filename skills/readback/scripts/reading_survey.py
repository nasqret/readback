#!/usr/bin/env python3
"""Survey of the project's process language in the text of the reading edition -> <reading>/terminology-survey.md.

    python3 reading_survey.py [WORKSPACE] [--book DIR] [--reading DIR]        (or: rb.py reading --survey)

The text surveyed is what the reading edition contains: the reading copy of each note (as reading_build makes it, from the
notes as they are now), the summary and the overview of the book (as far as the reading edition takes them), the title page
and how-to-read.tex. Comments and the preamble of each note are not surveyed. Every count is made here; nothing is typed in.
The rules that the light build applies are read from light-rules.json (the 'replace' rows); the doubtful rows are proposals
only and none of them is applied. The doubtful and kept rows below are the defaults; a project replaces them with
<reading>/survey.json: {"doubtful": [[id, what, regex, "i" or "", proposal, question], ...], "kept": [[id, regex, why], ...]}.
Writes terminology-survey.md and nothing else.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import reading_build as br                     # noqa: E402
from reading_tex import Layout, drop_command, jread   # noqa: E402

# (id, what it counts, regular expression, flags, proposal, question)  -- the doubtful terms
DOUBTFUL = [
    ("unit", "\"unit\", \"units\" (a group of Lean files and declarations treated by one note or several)", r"\bunits?\b", re.I,
     "Replace by \"part\" or \"section of the argument\" where it is the project's grouping; keep the numbers (\"unit 148\") only in the cross-references that the chapters use, or call them \"block 148\".",
     "The word is structural: unit numbers are the keys of the cross-references between notes, of the chapter openers and of the declaration index. Rename everywhere, or only in the prose?"),
    ("unit-number", "\"unit 148\", \"units 140, 141\" (a unit named by its number)", r"\bunits?\s*~?\s*\d+", re.I,
     "Keep as a reference number, or \"block 148\".", "Same question; the numbers are those of the reading project's ledger."),
    ("this-unit", "\"the unit\" / \"this unit\" (the unit that the note treats)", r"\b(?:the|this|its|that|of the) unit\b", re.I,
     "\"the part of the proof treated here\", or simply \"this note\".", "Same question."),
    ("dossier", "\"dossier\" (the reading project's file on a unit)", r"\bdossiers?\b", re.I,
     "Delete the sentences that cite a dossier (they say how the note was prepared); where a statement relies on it, say \"the reading notes\" or give the source.",
     "Delete the provenance paragraphs altogether (see how-written)?"),
    ("member", "\"member(s)\" of a unit (declarations); mathematical \"member of a set\" is included in the count", r"\bmembers?\b", re.I,
     "\"declaration\" for the project's sense; leave the mathematical sense.", "Needs a context-by-context edit; about half are mathematics."),
    ("how-written", "run-in heading \"How this note was written.\"", r"How\s+this\s+note\s+was\s+written", 0,
     "Leave out of the light edition (the paragraph reports the preparation of the note: dossier, program check, revision); the full edition keeps it.",
     "Remove the whole paragraph from the light edition?"),
    ("revision", "run-in heading \"Revision.\" (referee reports, second readings)", r"\\subhead\{Revision\.\}", 0,
     "Leave out of the light edition; the full edition keeps it.", "Same."),
    ("first-person", "\"I read ...\", \"we read ...\" (the writer's account of what was read)", r"\b(?:I|we)\s+(?:read|compared|checked|did not compare|did not open|followed)\b", 0,
     "Leave out with the provenance paragraphs; or in the passive (\"the Lean files were read in full\").", "Same."),
    ("mine-ours", "\"is mine\", \"is ours\", \"our\"/\"my\" (authorship of a remark or figure)", r"\b(?:is|are) (?:mine|ours)\b|\b(?:my|our) own\b", 0,
     "\"is due to the author of this note\", or delete.", "Epistemic: it says what is not in the source; keep with a neutral wording?"),
    ("second-reader", "\"the second reader\" (the project's second, independent reading of a unit)", r"\bsecond\s+reader\b", re.I,
     "\"an independent reader\" (when the sentence reports a comparison with the literature or a check), or delete the sentence.",
     "Attribution: the sentences say who found what; \"independent reader\" keeps that."),
    ("second-reading", "\"second reading\", \"the reading agent\", \"the other agent\"", r"\bsecond\s+reading\b|\breading\s+agent\b|\bthe\s+other\s+agent\b", re.I,
     "\"independent reading\"; delete \"agent\".", "Same."),
    ("the-reading", "\"the reading\" in the project's sense (\"the reading of (a) by program\", \"units of the reading\")", r"\bthe\s+reading\s+(?:of|by|cannot|and)\b|\bunits\s+of\s+the\s+reading\b", re.I,
     "\"the extraction\" / delete.", "Needs a context-by-context edit."),
    ("referee", "\"referee\", \"AI referee\" (the review pass)", r"\breferee", re.I,
     "\"independent reviewer\", or delete with the Revision paragraphs.", "Same as Revision."),
    ("structured-proof", "\"structured proof(s)\" (the reading project's level-2 format)", r"\bstructured\s+proofs?\b", re.I,
     "\"proof outline\" or delete with the provenance paragraphs; in the chapter openers (\"structured proofs checked\") say \"proofs read\".",
     "Rename or delete?"),
    ("leaf-steps", "\"leaf steps\", \\UnitSteps, \\UnitProofs, \\UnitMembers, \\UnitInNote (counts of the reading project)", r"\bleaf\s+steps?\b|\\Unit(?:Steps|Proofs|Members|InNote)\b", 0,
     "Delete with the sentence \"The program check ... covered N leaf steps of M proofs.\"", "Same."),
    ("program-check", "\"program check\", \"checked by program\", \"a program\"", r"\bprogram\s+check|\bby\s+(?:a\s+)?program\b|\ba\s+program\b", re.I,
     "\"a mechanical check\", or delete.", "Same."),
    ("input", "\"Input N\", \"Inputs\" (results of other units or of the background library that a note uses without proof)", r"\bInputs?\b", 0,
     "\"Imported result N\" (headings: \"Results used from another part\"); or \"Prerequisite N\".",
     "The label is on the order of 1,900 uses and in the cross-references (\\ref); rename the label word only (the numbers stay)?"),
    ("census", "\"the census\" (the program that lists declarations and arguments)", r"\bcensus\b", re.I,
     "\"the list of declarations\", or delete.", "Same."),
    ("write-up", "\"the write-up\" (this handout and the Lean write-up, both)", r"\bwrite-up\b", re.I,
     "\"this text\" (when it means the handout) / \"the proof\".", "Ambiguous in the source; needs reading."),
    ("agents", "\"agents\" (title page: readers and writer)", r"\bagents?\b", re.I,
     "Delete the line \"Readers: Claude agents ...\" from the title page of the light edition.", "Delete?"),
    ("notes-on-formal", "section title \"Notes on the formal text\"", r"Notes\s+on\s+the\s+formal\s+text", 0,
     "\"Remarks on the formal text\" (\"notes\" is also the name of the documents).", "Rename?"),
    ("renders", "\"renders\", \"rendered\" (a sentence of the note translates Lean's phrase)", r"\brender(?:s|ed)\b", re.I,
     "\"translates\" / \"corresponds to\".", "Four places."),
    ("concordance", "\"concordance\", \"table of declarations\" (left in a kept sentence)", r"\bconcordance\b", re.I,
     "\"table of declarations\" (already used in light-mode.tex).", "Two places."),
    ("lean-name-nouns", "\"declaration(s)\" in the project's sense (a named Lean statement)", r"\bdeclarations?\b", re.I,
     "Keep (Lean's own word).", "Keep."),
]


# looked at and kept: (id, regular expression, why)
KEPT = [
    ("formal text", r"\bformal text\b", "the notes' own word for the Lean text; the applied rules make \"Lean text\" agree with it"),
    ("handout", r"\bhandout\b", "the name of this document and of the full edition; it is in the sentences that point to the full edition"),
    ("pinned", r"\bpinned\b", "standard (\"pinned commit\", \"pinned version of Mathlib\")"),
    ("declaration", r"\bdeclarations?\b", "Lean's own word"),
    ("Lean's / in Lean", r"\bLean.s\b|\bin Lean\b", "the formal system itself, not process language"),
    ("claim", r"\bclaims?\b", "epistemic status: the announcement is a claim; do not remove"),
]




def tables_of(L: Layout):
    d = jread(L.reading / "survey.json", None)
    if not d:
        return DOUBTFUL, KEPT
    return ([(i, w, rx, re.I if fl == "i" else 0, p, q) for i, w, rx, fl, p, q in d.get("doubtful", [])],
            [tuple(x) for x in d.get("kept", [])])


def prose(tex: str) -> str:
    tex = re.sub(r"(?<!\\)%.*", "", tex)
    m = re.search(r"^\\begin\{document\}", tex, re.M)
    tex = tex[m.end():] if m else tex
    return drop_command(tex, "leanline")          # the reading edition prints nothing of the LEAN lines


def collect(ed) -> dict[str, str]:
    L, rules = ed.L, ed.rules
    texts = {}
    for slug in ed.note_slugs():
        tex, _ = ed.reading_source(slug)
        texts[slug] = prose(tex)
    s = (L.book / "summary.tex")
    if s.is_file():
        anchor = (rules.get("summary") or {}).get("replace_from")
        body = s.read_text(encoding="utf-8")
        howto = ed.template(ed.howto_name).read_text(encoding="utf-8")
        texts["summary"] = re.sub(r"(?<!\\)%.*", "", (body.partition(anchor)[0] + howto) if anchor else body)
    o = (L.book / "overview.tex")
    if o.is_file():
        cut = (rules.get("overview") or {}).get("cut_from")
        texts["overview"] = re.sub(r"(?<!\\)%.*", "", o.read_text(encoding="utf-8").partition(cut)[0] if cut else o.read_text(encoding="utf-8"))
    try:
        texts["title page"] = re.sub(r"(?<!\\)%.*", "", ed.title_source())
    except SystemExit:                                   # the book is not built yet: the survey goes on without its title page
        print("survey: no title page (build the book first); not surveyed", file=sys.stderr)
    return texts


def esc(t: str) -> str:
    """A TeX excerpt in a cell of a Markdown table: no pipe, no line break, and in a code span."""
    t = t.replace("|", "/").replace("`", "'")
    a, _, rest = t.partition("**")
    b, _, c = rest.partition("**")
    return f"`{a}`**`{b}`**`{c}`"


def hits(texts: dict, pat: re.Pattern):
    out = []
    for name, t in texts.items():
        for m in pat.finditer(t):
            w = 75
            out.append((name, " ".join(t[max(0, m.start() - w):m.start()].split())[-60:], m.group(0),
                        " ".join(t[m.end():m.end() + w].split())[:60]))
    return out


def sample(h):
    if not h:
        return []
    idx = sorted({0, len(h) // 2, len(h) - 1})
    return [h[i] for i in idx][:3]


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="reading_survey.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("workspace", nargs="?")
    ap.add_argument("--book", default="book")
    ap.add_argument("--reading")
    a = ap.parse_args(argv)
    if a.workspace:
        ws = Path(a.workspace)
    else:
        import rb
        ws = rb.find_ws()
    L = Layout(ws, a.book, a.reading)
    ed = br.Edition(L, False)
    texts = collect(ed)
    doubtful, kept = tables_of(L)
    lr = jread(L.light_rules, {}) or {}
    lines = ["# Terminology survey of the reading edition", "",
             "Generated by `reading_survey.py`; every number is computed from the text of the reading edition as it is now (the "
             "reading copies of the notes, the summary, the overview, the title page, `how-to-read.tex`). The notes may be edited "
             "meanwhile, so counts move; rerun to refresh.", "",
             f"Surveyed: {len(texts)} texts ({len([t for t in texts if t not in ('summary', 'overview', 'title page')])} notes), "
             f"{sum(len(t.split()) for t in texts.values()):,} words of TeX source (formulas included; commands count as words).", "",
             "**Applied** rows are rules of the light build (`light-rules.json`, applied by `rb.py reading --light` to the notes, "
             "the summary and the overview). **Doubtful** rows are not applied: each needs a decision (the last column). The "
             "decisions already taken (the example policy of `references/reading.md`) are implemented in `reading_light_text.py`; "
             "the counts below are those of the reading edition, before those rules.", "",
             "## Applied (uncontroversial)", "",
             "| rule | counts | replacement | three samples (before) |", "|---|---|---|---|"]
    tot_applied = 0
    for r in lr.get("replace", []):
        pat = re.compile(r["find"], re.S)
        h = []
        for name, t in texts.items():
            where = "notes" if name not in ("summary", "overview", "title page") else name
            if where in r.get("where", ["notes"]):
                for m in pat.finditer(t):
                    h.append((name, " ".join(t[max(0, m.start() - 45):m.start()].split())[-40:], " ".join(m.group(0).split()),
                              " ".join(t[m.end():m.end() + 45].split())[:40]))
        tot_applied += len(h)
        sm = "<br>".join(esc(f"{x[0]}: ...{x[1]} **{x[2]}** {x[3]}...") for x in sample(h))
        lines.append(f"| `{r['id']}` | {len(h)} in {len({x[0] for x in h})} texts | `{r['find']}` -> `{r['replace']}` | {sm} |")
    lines += ["", f"Total hits of the applied rules: {tot_applied:,}.", "",
              "## Doubtful (not applied; decision needed)", "",
              "| term | count | texts | what it counts | three samples | proposal | question |", "|---|---|---|---|---|---|---|"]
    rows = []
    for tid, what, rx, fl, prop, q in doubtful:
        h = hits(texts, re.compile(rx, fl))
        rows.append((len(h), tid, what, h, prop, q))
    for n, tid, what, h, prop, q in sorted(rows, key=lambda x: -x[0]):
        sm = "<br>".join(esc(f"{x[0]}: ...{x[1]} **{x[2]}** {x[3]}...") for x in sample(h))
        lines.append(f"| `{tid}` | {n:,} | {len({x[0] for x in h})} | {what} | {sm} | {prop} | {q} |")
    lines += ["", "## Looked at and kept", "", "| term | count | why kept |", "|---|---|---|"]
    for tid, rx, why in kept:
        lines.append(f"| {tid} | {len(hits(texts, re.compile(rx, re.I))):,} | {why} |")
    lines += ["", "## Notes on the survey", "",
              "* \"Unit\" and \"member\" also occur in mathematics (unit group, member of a set); these rows count both senses, so a "
              "rule on them needs a reading of each context.",
              "* Statements about what was and was not checked are epistemic status, not process language, and are on no list.",
              "* The generated numbers that the notes print (`\\UnitMembers`, `\\UnitSteps`, `\\UnitProofs`, `\\ConcDecls`, `\\PinText`) come "
              "from each note's `data.tex`; a rule on the sentences that use them is a rule on the sentence, not on the number.", ""]
    out = L.reading / "terminology-survey.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"{out.relative_to(L.ws)}: {len(texts)} texts, applied hits {tot_applied}, doubtful rows {len(rows)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
