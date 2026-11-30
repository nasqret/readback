# The notation graph

A book made of many notes needs one notation. Without it a letter means a field in one note and a group in the next, a
function of four Lean arguments is written with two in one place and with four in another, and a symbol is used
chapters before it is defined. The notation tools read the notes and build the **graph of the notation**, in the style of
Bourbaki: what a symbol uses, where it is set, which convention allows a short form, and in which scope a letter has its
meaning. They check five invariants by program and write the pointers that repair the forward uses. They never change
a note.

This is the second layer of the signature rule (`notes.md`): there a note keeps the arguments of every function that
the archive defines; here the whole book does, with one meaning for every letter in every scope.

## Run

```
python3 tools/rb.py notation extract  [--export DIR] [--out DIR]   # dag.json, uses.json
python3 tools/rb.py notation check    [--strict]                    # violations.json (I1-I5)
python3 tools/rb.py notation report                                 # report.md, proposal.json, index/*.html
python3 tools/rb.py notation slices                                 # the findings split by chapter
python3 tools/rb.py notation pointers [--print] [--write]           # forward pointers (dry run unless --write)
python3 tools/rb.py notation letters --from-memory                  # once: letters.json from an older MEMORY.md
python3 tools/rb.py notation all                                    # extract, check, report
```
Without `rb.py` wiring: `cd skills/readback/scripts && python3 -B -m notation <command> --ws WORKSPACE ...`. Standard library
only; `pdfinfo` (poppler) is needed only for `pointers --check-pdf`. Extraction of a book of 47 notes (43,000 uses) takes
ten seconds, the check less than a second.

Everything is read from the workspace and written to `book/notation/` (`--out`). The notes must be built first: the pages,
numbers and named destinations come from `notes/<slug>/build/<slug>.aux`; without them the graph is complete but every
page is empty and `pointers` reports destinations without a place.

### What it reads, and how to configure it

| input | where | if absent |
|---|---|---|
| chapters and the reading order of the notes | `book_outline.outline(ws)` (readback.json "book") | one chapter per unit |
| the notes | `notes/<slug>/<slug>.tex` and the files it inputs, `spec.json`, `concordance.json`, `reader.json`, `build/<slug>.aux` | the note is skipped by its missing file |
| the letter table | `book/notation/letters.json`, else the letters of `MEMORY.md` parsed by rules | no letters: only the notes' own letters are checked |
| the overview (optional front text with its own Settings) | `book/handout/overview.tex` (macros `\ovsec`, `\ovset`, `\ovthm`, `\ovstm`) | there is no overview; position 0 stays empty |
| page numbers of the book | `book/handout/handout.aux`, `.toc` | the book's pages are empty |
| Lean's full forms | `export/signatures.json.gz` (binders in order, printed signature, position) and `export-deps.json.gz` (constants used by type and value) | **no Lean full forms**: the report says so, I5 is not checked, an I3 omission is judged by the notes' specs only |

Settings in `readback.json`, key `notation` (each also an option):

```json
"site_url": "https://example.org/book",
"notation": {"export": "export", "notes_url": "https://example.org/book/notes/", "letters": "book/notation/letters.json",
             "overview": "book/handout/overview.tex", "handout_dir": "book/handout", "book_name": "handout",
             "book_word": "handout", "out": "book/notation"}
```
`notes_url` (else `site_url` + `/notes/`) is the base of the published note PDFs, used by `pointers` in
`\notelink{slug}{destination}{symbol}` = `\href{<notes_url><slug>.pdf#nameddest=<destination>}`. Without it the links are
relative (`<slug>.pdf#nameddest=...`), which works only where the note PDFs lie in one directory; the command says so.
`export` defaults to `export/` or `../export/` of the workspace when it holds `signatures.json.gz`.

### The letter table `book/notation/letters.json`

The letters that the whole book, a chapter or a unit fixes are data, not prose:
```json
{"schema": "readback/notation-letters/1", "items": [
  {"sym": "\\Lambda", "gloss": "the von Mangoldt function", "scope": "global"},
  {"sym": "k",  "gloss": "a number field", "scope": "chapter:V"},
  {"sym": "X",  "gloss": "a finite set",   "scope": "unit:141/150"},
  {"sym": "x",  "gloss": "a point of the lattice", "scope": "note:seesaw-identity"},
  {"sym": "\\Sigma", "gloss": "the set of places", "scope": "overview"},
  {"sym": "m(D)", "gloss": "the multiplicity, a function of the data D", "scope": "global", "kind": "full form"},
  {"sym": "\\kappa", "gloss": "the exponent", "scope": "chapter:VII", "kind": "renaming", "was": "k"}]}
```
`scope` is `global`, `overview`, `chapter:<numeral>`, `unit:<id>[/<id>...]` or `note:<slug>`; `kind` is `letter` (default),
`full form` or `renaming`. A workspace whose letters stand in the prose of `MEMORY.md` (bullets with the word "letters",
scopes written `Chapter V:`, `unit 141:`, `(N3: slug)`) needs no change: the reader `parse_memory` takes them. Run
`notation letters --from-memory` once to write the table, then read and correct it; it is the better place to fix a letter
than prose. On the first large book the table parsed from `MEMORY.md` and the one written from it gave identical counts.

## The graph (`dag.json`, `uses.json`)

Nodes, in reading order of the documents (the overview at position 0, then the notes chapter by chapter, the units of a
chapter in order, the notes of a unit in the outline's order):

* **definition**: a symbol that the text defines. Its id is `def:lean:<Lean name>` (a declaration of the archive, with
  Lean's explicit arguments, the full form), `def:tex:<hash>` (a macro of a note that no Lean name is attached to),
  `def:hand:<hash>` (a symbol only a notation list explains) or `light:<note>:<macro>` (a short form: fewer slots than
  Lean has explicit arguments). It has its `forms` (how each note writes it), its `sites` (where it is set: defined,
  recalled, a Setting, defined here, pointed at by a notation list) and `use_count`.
* **letter**: a bare letter with its meaning in one scope (`let:<scope>:<letter>`; scopes: a note, a chapter, a unit,
  the book).
* **convention**: a scope and the objects it fixes: the letter table (global), a chapter's letters, a unit's, a note's
  conventions, a numbered Setting, a section that says "Throughout", an abbreviation ("we abbreviate $b=b(S)$"). It has
  `fixes` and, for a short form, `licenses`.

Edges: **uses** (A's definition uses B: by the TeX of its form, by the text of its defining statement, by Lean's type or
value), **abbreviates** (a short form stands for a full form, under a named convention), **in-scope** (a node lies in a
convention; conventions nest Setting, note, chapter, book). `uses.json` records every use of a defined symbol: where it
stands, the arguments as written, the macro (or "hand" when written without it). Anchors are stable (a readable part and
six hex digits of a SHA-1), so a site can link to every symbol.

## The invariants (`violations.json`)

* **I1 acyclic.** The definitions' uses read from the text and the TeX, Lean's dependencies, the nesting of conventions
  and the abbreviations each form a graph without a cycle. A cycle of the text is reported with a shortest cycle, the
  edge that Lean does not have (`breakable`) and how many edges are forward mentions. A cycle is repaired by a forward
  pointer or a reordering, not by deleting a use.
* **I2 defined before use.** Every use in a note's body comes after a place where the symbol is set, or has an explicit
  forward reference: the statement cites the label of the site, the section's opening paragraph says where it is set, or,
  for a symbol set only in a later note, the note's `pointers.tex` records it (below). The kinds are counted: set
  before; forward with a reference; forward within the note without one (the hard case); set only in a later note, with
  or without a pointer; never set (listed in the notation list, or not).
* **I3 omitted arguments are fixed.** An argument a written form omits is fixed by a convention in scope at the use. It
  is checked for notations with fewer slots than Lean's explicit arguments (every use, licensed or not), for uses with
  fewer braced arguments than the macro takes, for letters written for full forms, and for implicit arguments shown as a
  fixed letter. *Unlicensed uses* are the hard count.
* **I4 one meaning per letter per declared scope.** In one note: a letter with two entries of different meanings (a second
  meaning is accepted when the entry says where: "$F$ also a number field in Lemma 6.2"), alternatives ("..., or ...").
  Across notes: a letter fixed globally with another meaning in a note; a letter with several meanings across the
  notes of a chapter or across chapters (meanings compared by their first content words: read the result, it is an upper
  bound); one form for several Lean declarations; one declaration in several forms.
* **I5 slots agree with Lean.** A notation's slots against the explicit arguments before the colon of Lean's printed
  signature: agree; fewer; more-curried (slots for arguments of the function value); more-phantom (a slot Lean has no
  binder for); renamed. Needs the export; without it nothing is compared.

`check --strict` exits 1 when a hard violation exists (a cycle, a forward use within the note with no reference, an
unlicensed omission). I2 and I3 read the notes' text and their `pointers.tex`; run `pointers --write` and rebuild, then
`extract` and `check` again.

## Forward pointers

When a note uses a symbol that only a later note sets, the book is not reordered (reordering breaks the argument's
order): the note gets, after its title, a paragraph that lists such symbols, each linked to the statement that sets it.
`pointers` finds exactly the I2 class "set only in a later note" (sites in reading order; a derived expression such as
`\lx{D}` = $\log x(D)$ is set where its last constituent is), writes the symbol as the note writes it (its own macro with the
arguments of its first complete use), names the statement ("Definition~2.9", "the conventions of Section~2", "Section~3") and
the named destination in the target's PDF, and writes `notes/<slug>/pointers.tex`:

```
% pointer def:tex:2d230d854467 -> column-chain-divisibility#theorem.2.9
\providecommand{\notelink}[3]{\href{<notes_url>#1.pdf\#nameddest=#2}{#3}}
\textbf{Notation from later notes.} ...
Set in the note \emph{...}: \notelink{column-chain-divisibility}{theorem.2.9}{$\nsw{d}{p}$} (Definition~2.9). ...
```
The `% pointer` lines are what `check` reads to count a use as "with a pointer". The note `\input{pointers.tex}` once. Dry run
by default (`--print` shows the text); `--write` writes the files and removes the stale ones; `--check-pdf` checks every
destination in the target's PDF with `pdfinfo -dests`. The output depends on nothing but the inputs: two runs give the same
files. A symbol that cannot be written in the note's letters, or has no destination, is listed and not linked.

## The method in four phases

1. **Extract and check.** `extract`, `check`, `report`. The report counts the graph per chapter and ranks the twenty most
   important findings (an object written two ways, a cycle, an unlicensed omission, a redefined global letter). Read it
   before anything else; it says what the notation of the book is, with numbers. `report` also writes `proposal.json`: per
   chapter the candidate objects for a convention (the arguments a convention would remove, the exceptions, the notes that
   already fix it) and a short form of the ten most used symbols with the letters it would collide with.
2. **Proposals per chapter.** One agent per chapter reads its slice (`notation slices`: the chapter's findings only, a few
   thousand tokens) and the notation lists of its notes, and writes a proposal as data and prose, **editing no note**:
   `notes` (with the written arguments), `policy` (scope of globals, one meaning, short forms, renaming rule), `globals`
   (each handout-wide letter and what the chapter does with it), `clashes` (id, kind, letter, notes, what is kept, the
   renames `{note, meaning, new letter, why}`), `conventions` (id, scope `{kind, notes, where}`, `fixes`, the sentence to be
   written, the short forms it licenses with the arguments removed), `letters` (every letter of the chapter, per note, with its
   meanings), `light_forms`, `unresolved` (questions for the owner, numbered). **Consolidation** is mechanical: put the
   proposals side by side; list the letters with different meanings in overlapping scopes, the fresh letters claimed twice,
   the globals each proposal renamed, the glyphs two proposals gave; merge the unresolved questions of all chapters into one
   list of owner questions. Nothing is decided there; where proposals disagree both positions are shown with their sources.
3. **The owner's decisions and the letter table.** The owner answers the merged questions (below, an example). Then the
   table is built mechanically from the decisions: conventions renumbered, one alphabet per chapter allocated so that no
   glyph has two meanings, the renames made final (with the proposed ones that the allocator moved), short forms withheld
   where their letter has another meaning in the note, a list of the **defaults taken** where no decision exists (each with
   its alternative and its source, for the owner to overrule), the per-chapter letter tables (every letter with its scope
   and status: kept, renamed to ..., declared locally), and checks: one meaning per letter per scope; no glyph in two
   alphabets; every short form's arity against its full form; no short form where its letter has another meaning. It is a
   PDF and a JSON for the owner's review; **no note changes before the owner has read it.**
4. **Application.** By renames (a script reads the table, one chapter group at a time, and rewrites macros and bare letters
   in the notes and specs), by declarations (a local second meaning is declared at its place; a convention is a numbered
   Setting that the statements cite, with its scope in its first sentence), and by pointers (`pointers --write`, the
   note inputs `pointers.tex`). Rebuild the notes, then `extract` and `check` again: the counts of I2, I3 and I4 fall, and
   what remains is each item read once. Before and after reports are kept in the workspace's journal.

Phase 3 is a **method** in this skill, not a program. The builder of the first large book (`scripts/notation/examples/phase3-first-book/`:
loaders, convention renumbering, the alphabet allocator, the renames, the typesetter) hard-codes that book's chapters,
notes, decisions and proposal files; it is kept as an example of the pieces, not as a tool. What generalises is the data
(the letter table, the decisions, the per-chapter proposals) and the checks, which `check` already runs on the graph.

## The owner's four decisions of 28 November 2026 (an example policy)

After the five chapter proposals of a book of 47 notes in eight chapters, the owner was asked four questions and chose
the recommended answer to each. They are the policy of that book, recorded in its `MEMORY.md`; another book adopts or
changes them in its own words.

1. **Shortened forms only in the light reading edition.** There each short symbol is introduced by a numbered convention
   that writes the full form with every argument, and every use links to it. The full book keeps the signature rule
   unchanged: every argument at every use. (So a convention removes arguments only in the light edition, and `check` counts
   the licence: an unlicensed omission is a violation.)
2. **Declared scopes (Bourbaki).** A handout-wide letter is reserved wherever the convention that fixes it is in force.
   Every convention states its scope (chapter, note, section). Outside it a note may reuse a letter after declaring it
   locally. The graph records every scope. (This is what "one meaning per letter per *declared* scope" in I4 means.)
3. **Forward pointers, not reordering.** The 112-symbol cycle of one unit is broken by a short opening paragraph in each
   note that lists, with links, the symbols it takes from later notes; the theorem stays first.
4. **The letter package** for all chapters: the Riemann zeta is always written with its argument, a root of unity always with
   its subscript; one letter for the lift index, one for a homomorphism, one for finite places (with its dependence on the
   data written in full); fixed letters for the polar functions, for a CM datum, for rings of integers, for the auxiliary
   pair, for weights, for characters of the ideles, for the exponent; one symbol for two Lean declarations only where the
   note first proves them equal; fresh letters from one alphabet per chapter, so that no glyph has two meanings.

## Running it with agents, at low cost

The graph is built once, by program, and every later step reads slices of it. What costs tokens is reading a note; what
does not is the graph.

* **Phase 1 by the writer, alone**: `extract`, `check`, `report` cost nothing in tokens. Read `report.md` (a few pages).
* **Phase 2, one subagent per chapter** (or per group of small chapters), at the lowest effort that reads a notation list
  properly. Give each: `book/notation/slices/<chapter>.json` (its findings), `proposal.json`'s entry for the chapter, the
  `% notation` sections of its notes (`\nt{...}{...}` entries; not the proofs), the letter table, the owner's standing
  decisions, and the output schema above. Instruct: propose, edit no file in `notes/`, count only from the graph, list a
  question for the owner rather than decide one. A chapter of ten notes needs the notation lists and the findings, not the
  400 pages of proofs. Run the chapters in parallel; they are independent because the letter table and the globals are shared
  data.
* **Consolidation, by program**: merge the proposal files; the owner questions are the only thing a person reads.
* **Phase 3, by program** from the decisions; the owner reads the PDF.
* **Phase 4, one subagent per chapter group** for the renames and declarations that need judgement (a letter that must be
  renamed where it means a second thing); the mechanical ones are a script over the table. After each group: rebuild
  its notes, `extract`, `check`, and compare the counts; stop at the first count that rises.
* **Never** let an agent change the macro of a Lean-backed definition to fewer slots: the signature rule and I5 refuse it.

## Output files

| file | made by | what |
|---|---|---|
| `dag.json`, `uses.json` | `extract` | the graph and every use of a defined symbol |
| `violations.json` | `check` | I1-I5 with their places and counts |
| `report.md`, `proposal.json`, `index/*.html` | `report` | the counts, the twenty most important findings, the proposal per chapter, a draft notation index with a page per chapter |
| `slices/<chapter>.json`, `slices/index.json` | `slices` | the findings of one chapter |
| `notes/<slug>/pointers.tex` | `pointers --write` | the forward-pointer paragraph of a note |
| `letters.json` | by hand, or `letters --from-memory` | the handout-wide letter table |

## Wiring in `rb.py`

`rb.py notation <command> ...` dispatches to `notation.cli.main(argv)` (`from notation.cli import main` with the directory of
`rb.py` on `sys.path`) with `--ws WORKSPACE` put in front of the remaining arguments. `carry_tools` must copy
`scripts/notation/*.py` (not `examples/`) to `tools/notation/`, next to `book_outline.py`, which the package imports.
`readback.json` takes the keys above.
