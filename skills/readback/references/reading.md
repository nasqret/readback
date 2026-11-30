# The reading edition and the light edition

The book (`references/book.md`) is the reference edition: every note as built, with its Lean apparatus. Two further editions
are made from it, for readers who want the mathematics only. Both are produced by `scripts/reading_build.py`
(`rb.py reading`); neither writes under `notes/` or into the book's folder.

| edition | what a reader gets |
|---|---|
| **reading** | the book's summary, overview and notes with the same statements and proofs, without the Lean apparatus: no LEAN lines, no Lean names or links, no concordance (Appendix A), no remark that is only about Lean bookkeeping, no catalogue or record of checks. The last page says where the apparatus is |
| **light** | the reading edition, and in addition: short forms of the notation, each introduced by a numbered convention that gives the full form, a block of conventions at the head of every note, the project's terminology rules (notes and chapters instead of units, "Fact" for "Input", no process language, "Remarks on the formal proof"), and chapter PDFs |

```
python3 tools/rb.py reading [--light] [--book DIR] [--reading DIR] [--table FILE]
                            [--notes SLUG ...] [--handout-only] [--source-only] [--jobs N]
python3 tools/rb.py reading --record-hashes
python3 tools/rb.py reading --rehash SLUG "RUN-IN TITLE"
python3 tools/rb.py reading --normal-check SLUG ...
```

`--book` is the book's folder (default `book`; the generated files of `rb.py book` must be there: `rb.py book --no-pdf` is
enough), `--reading` the folder of the policy and of the outputs (default `<book>/reading`), `--table` the letter table
(default `book/notation/phase3/letter-table.json`). `--source-only` writes and lints the TeX of the copies and runs no LaTeX.
`--notes` builds only those notes (no handout). Needs LuaLaTeX with latexmk and poppler; **pypdf**, when installed, for the
link checks, the chapter PDFs and the light checks (without it they are reported as not run). The build refuses to start with
less than 2 GiB free (`READING_MIN_FREE_GIB`).

Outputs, in `<reading>/` (reading edition) and `<reading>/light/` (light): `reading-handout.pdf` (`reading-handout-light.pdf`),
`notes/<slug>.pdf`, `chapters/{front-matter,I,II,...,back-matter}.pdf` (page labels are the book's printed numbers),
`report.json` (`report-light.json`), and for the light edition `light-report.md`, `terminology-report.md`, `check-d.json`.
The copies and the LaTeX runs are in `<reading>/build/`; all of it is ignorable by git.

## The policy is data

Everything that is a decision of the owner or of the project, and not of the method, is a JSON file in `<reading>/` (the
workspace's `book/reading/`). The skill provides the engine, these schemas, and a worked example in
`assets/reading/example/` (a workspace of two notes; the tests run on it).

| file | what it holds |
|---|---|
| `rules.json` | `notes: {slug: {"drop": [{"block": "<run-in title>", "why", "sha256"}], "edit": [{"old", "new", "why"}]}}`; `titlepage.edit`, `summary` (`edit`, `replace_from`: the heading line of the summary's last section, which `how-to-read.tex` replaces), `overview` (`edit`, `cut_from`: the heading of a closing table of Lean names, cut with the table that follows). Every `edit` must match exactly one place, white space aside, or it is reported and not applied |
| `light-rules.json` | `titlepage.edit`; `summary_remove: [{"start", "until"}]` (a section of the summary that only tells how the notes were made); `chapter_openers: {"find", "replace"}` (what a unit line of a chapter opener keeps); `replace: [{"id", "find", "replace", "where"}]` regular expressions (`.` also matches a newline) for the notes, the summary, the overview |
| `light-edits.json` | `edits: [{"in": slug or "summary" or "overview", "kind": "deleted" or "rephrased", "find", "replace", "count"}]`: the process language that no rule can tell from mathematics. `deleted`: a sentence or clause that only says who read, compared or checked what; `rephrased`: the mathematics (a correction, where a statement ends, a relation to the literature) kept as a neutral remark. `find` matches white space loosely and must match `count` places (default 1) |
| `light-policy.json` | `macro_prefix` (count macros `\<prefix>ReadingNotes`, ...); `written_in_full: {"why", "forms", "contains", "lean"}`, forms of the letter table that are written in full whatever the table says (the symbol is compared without white space); `terminology: {input_word, fact_word, retitle_from, retitle_to, process_blocks}`, the words of the example policy below |
| `light-conventions.json` | `{convention id: {"fixed": the sentence on what it fixes, "exceptions", "rule_text", "scope": {note: phrase}, "args": {Lean name: TeX}, "rule": {...}}}`, hand-written from the table |
| `light-scopes.json` | where a convention is in force inside a note when that is less than the whole note: `{id: {note: {"from": "2.3"} \| {"sections": [4, 5]} \| {"sections_range": [1, 7]} \| {"all": true} \| "none" \| "statement"}}` |
| `book/notation/phase3/letter-table.json` | the table of conventions (below) |
| `reading-mode.tex`, `light-mode.tex`, `reading-handout[-light].tex`, `how-to-read[-light].tex` | templates; the skill has generic ones in `assets/reading/`, and a file of the same name in `<reading>/` wins |

## The reading edition

For every note a copy of `notes/<slug>/<slug>.tex` is made in `<reading>/build/notes/<slug>/` and compiled there with
`TEXINPUTS` set to the note's own folder, then `<reading>/`, then the skill's templates, so that `data.tex` and the macro files
are those of the normal build. The copy:

1. inputs `reading-mode.tex` right before `\begin{document}`: `\leanline`, `\lean`, `\leanquote` and `\quoted` print nothing,
   `\href` prints only its text, so no hyperlink leaves the document;
2. has no Appendix A (from `\head{Appendix A. Concordance with the Lean artifact}` to `\head{Notation}`), and the sentence of
   the opening box that pointed to it ("Appendix~A is the concordance of \ConcDecls{} declarations.") becomes
   `\ReadingBoxSentence`, which says that the names and the concordance are in the full edition;
3. leaves out of the section *Notes on the formal text* the remarks that `rules.json` lists (below);
4. has the edits of `rules.json` for the sentences that pointed into the removed apparatus;
5. is linted: a copy that still names Appendix A, the concordance, a LEAN line, a quoted statement, a Lean name outside a LEAN
   line, a link or github is a problem; so are LaTeX errors, undefined references and missing glyphs.

**Remark classification.** A remark is a block of the section that begins with a run-in title (`\subhead{...}`, `\textbf{...}`
or `\emph{...}`) or an item of a list inside such a block. Each remark that is purely about Lean bookkeeping (argument lists
as the census reads them against Lean's signatures, statements the census cuts at a local definition, letters of the formal
text, declarations without a statement of their own, implicit and default arguments) was read and classified by a person; the
rule names it by its run-in title and records the **SHA-256 of its text** (`--record-hashes` fills it in for rules without one).
Every other remark stays: mathematics of the formal statements, conventions such as junk values, what was and was not
checked, references, revisions; when unsure, keep. A remark that has changed since it was classified is kept and the build says
so: read it, and if it is still pure bookkeeping, `--rehash SLUG "RUN-IN TITLE"` records its new hash; if not, delete the rule.
A numbered remark that is left out still takes its number (`\readingskipitem`), so references such as "note 4" stay right, and
`\readingdropnote` says at the head of the section that remarks were left out. A list must keep one item at least.

**The handout.** `reading-handout.tex` is compiled in `<reading>/build/handout/` with the book's preamble (the book's own
`generated/preamble-stack.tex`, or the project's `preamble.tex` that its own template inputs), so fonts and page design are the
book's. The title page is the book's (`generated/titlepage.tex`; or a file that `rules.json` `titlepage.source` names), its
edition line changed and a note on this edition added; the summary and the overview are the book's, with the pointers to the
catalogue and the record of checks adjusted; the chapters are the book's `generated/chapters.tex` with the reading notes in
place of the full ones. The counts of the last page (`\rbReadingNotes`, `\rbReadingNotePages`, `\rbFullNotePages`,
`\rbLeanLinesRemoved`, `\rbConcordanceRows`, `\rbRemarksLeftOut`, `\rbOverviewRowsCut`) are computed.

**Gates** (in `report.json`): every reading note builds; `pdftotext` of every reading PDF (notes, handout, chapters) has no
line with the word LEAN and no github.com, and `pdfinfo -url` lists no github.com link; the internal links of the notes
survive their inclusion in the reading handout (`book_links.check_note_links`); the chapter PDFs add up to the handout's
pages. `--normal-check SLUG ...` rebuilds those notes normally (`rb.py note`) and records their `problems.json` and whether
their PDF is byte-identical to the one before: the proof that the editions did not change a note.

## The light edition

Short forms of the notation, as the owner decided on 28 November 2026: a short form appears **only** here, each is introduced by
a numbered convention that writes its full form with every argument, every use links to the convention, and the scope of a
convention is declared (as Bourbaki does). The notes and the full book are not touched.

### The bounded exception to the signature rule

The signature rule of `SKILL.md` stands in the notes, in the dossiers and in the full book: a defined function is written with
every explicit argument of its Lean definition at every occurrence; no argument is fixed and dropped. The light edition makes
one **bounded exception, in the light edition only**: a short symbol (a function written with fewer arguments than its
definition has) is allowed when and only when

1. a **numbered convention** of the note introduces it, giving its **full form with every argument** and the objects that the
   convention fixes, in a block at the head of the note ("Conventions of this edition");
2. **every use of the short symbol links to that convention**;
3. the short form is printed only **where the convention is in force** (its scope is declared) and **only when every dropped
   argument holds, literally, the object that the convention fixes**; any other object (`D'`, `D_1`, `\mathcal D`) keeps the
   full form.

The full book keeps the rule without exception; the light edition says so on its title page and in the block of every note, and
a note's own text, statements and hypotheses are not changed, only how a notation macro prints.

### The letter table

`letter-table.json` is the project's table of conventions. Fields used by the build:

* `conventions`: a list of `{id ("I.1"), chapter, notes: [slug], level ("chapter", "note", "section", "statement", ...), fixes:
  [objects], kind ("drops_arguments" or "meaning_only"), light_forms: [...], removed_final, ...}`;
* a light form: `{full, light, status, dropped, removed, notes, by_note, withheld_notes, lean, full_args}`: `full` and `light`
  are TeX; the full form is either a template with slots (`w(#1,#2)`) or written out; `dropped` names the arguments that the
  light form drops (by name, or by number); `status` is `licensed` or `licensed-after-rename` (the second only when the note's
  macro already has the full form of the table); anything else is reported as not built; `withheld_notes` are notes where the
  table withholds the form;
* `counts.per_chapter` and `counts.total`, for the report.

For each note the build takes every convention that names it and every light form that is licensed, not withheld in this note and
not in `light-policy.json` `written_in_full`. It finds the note's macro for the form: the `\newcommand` lines of the note, of
`data.tex` and of the note's other macro files make a registry (name, slots, body); a form is matched by the body of a macro
(the table's full form with the slots as `#1`, `#2`, or with the objects written out), and for a form with a Lean name also by
the `notation` of the declaration in `spec.json`. A light form that drops a slot in a way that is not unambiguous, a phrase that
is not a symbol, and a form for which no macro of the note has the table's full form are not printed and are counted by cause.

It then writes `light-layer.tex`, an override of each macro matched that prints the light form, as a link to the anchor of the
convention (`\hyperlink{lc:ID}`), exactly when the position in the note (section and theorem counter) is in the scope of the
convention **and** every slot that the light form drops holds, literally (expl3 `\tl_if_eq:nnTF`, nothing expanded), the object
that the convention fixes; otherwise it calls the original macro with all its arguments. Two conventions in force together that
give different short forms for one full form are a conflict of the table: the more specific one (more slots fixed, else the
narrower scope) wins, and where they are equally specific neither is printed. A light form whose macro uses a command that the
note does not define is not printed (a guard at load time, reported). A link cannot contain a link: a symbol inside the argument
of a light form is written in full. A convention of the kind "every symbol defined as a function of the fixed object is written
without it" (`light-conventions.json`, `rule`) is expanded over the macros of the note where the notation makes it unambiguous
(`drop_slot`), and the rest stay in full and are counted by reason.

Every note opens, after its title, with the block **Conventions of this edition**: for each convention in force its number, its
scope, the sentence on what it fixes, and the list "short for full", the full forms being the note's own macros called with the
fixed objects. A convention with no light form in the note is not stated; meaning-only conventions always are.

### Checks of the light edition (`report-light.json`, `light-report.md`)

* (a) the PDF of each note has as many link annotations to `lc:<convention>` as light forms printed (counted when the page is
  shipped out), every one resolves, and goes to a convention stated in the same note;
* (b) the position of every light form printed lies in the scope of its convention;
* (c) SHA-256 of every file of `notes/` (without `build/`) and of the book's folder before and after the build: the build did not
  change them;
* (d) light forms printed against the table's `removed`, by convention and note, with the causes of the differences (forms not
  licensed, not matched to a macro, conflicts, scope).

The build is a failure when a note has a problem, including a failed check (a) or (b).

## The example policy: the owner's decisions of 28 November 2026

These are the decisions of the first project; they are the defaults of the terminology module and the content of the example
policy files, and a project may decide otherwise by changing the data.

* **Short forms only in the light edition**, each introduced by a numbered convention giving the full form; full book, notes and
  dossiers keep every argument (the exception above).
* **"Fact" for "Input"**: a result that a note takes from elsewhere (labels, references, headings, macros that print the word).
  Lower-case "input" is left, because it is also mathematics, and counted.
* **Notes and chapters instead of units.** "unit 148" becomes "the note *Title*" when one note treats the unit, "Chapter VI" when
  several do, "this note" for the note's own unit; a unit that no note treats becomes "the part of the archive on *Title*"; "this
  unit" becomes "this note" (or "this group of notes").
* **Process paragraphs removed**: the paragraphs "How this note was written." and "Revision.", every sentence of plain prose that
  speaks of a dossier, the second reader or reading, the reading agent, the referee, a program check, the census, leaf steps,
  structured proofs or what "I read", and the parenthetical forms of these. A sentence that mixes such a term with a formula is
  kept and counted in `terminology-report.md` for a person to decide; `light-edits.json` holds the person's decisions.
* **"Remarks on the formal proof"** for "Notes on the formal text".
* **Written in full whatever the table says**: a symbol the owner decided never to abbreviate (in the example project, `E(D)` and
  `E(P, mu)`), in `light-policy.json` `written_in_full`.

What the build counts and leaves for the owner is in `terminology-report.md`: replacements by rule with their hits, and the
leftovers (unit, member, input, process terms still in the text, and how many stand in a sentence with a formula).

## Maintenance

* A note changed: build it normally (`rb.py note`), then `rb.py reading`. A kept remark whose text changed is reported with the
  command to re-record it; an edit that no longer matches is reported; a light edit that no longer matches is reported.
* A remark to leave out: add `{"block": "<run-in title>", "why": "..."}` under the note in `rules.json`, then `--record-hashes`.
* A new convention: add it to the letter table, its sentence to `light-conventions.json`, its scope to `light-scopes.json` when
  it is not in force in the whole note; the build says which forms it could not match and why.
* The reading edition needs the book's generated files: when a note is added to a chapter, rebuild the book first.

## What is not removed cleanly

* Some LEAN lines carry a short remark beside the Lean names; they are part of the line and go with it (`report.json` counts
  them as `lean_lines_with_a_remark`). The full edition has them.
* A few kept remarks list the letters of the formal text, where the note's notation relies on them; where these are in the Lean
  font, `report.json` warns. They are text, not links.
* The chapter openers keep the book's list of units (state, declarations), since the overview refers to it; the light edition
  keeps only the title and the number of declarations.
