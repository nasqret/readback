# The map

## What exists in every workspace

`rb.py status` writes `STATUS.md` (a table of units with their state and counts) and `map/MAP.md` (a Mermaid
graph: an arrow from a unit to a unit that uses it; green = note and structured proofs, amber = structured
proofs checked, blue = dossier not yet checked, grey and dashed = not read yet) and `map/map.json`. Run it after
every change. Grey entries are a feature: they show the scale of the artifact and what is still to come, with
true numbers. Never hide them, and never colour a unit above what the checks say. A unit turns green only
when its dossier passes the check on the present sources and built notes of its own treat every named member
that the dossier does not set aside; a definition that the note of another unit cites for its setting stays
unread, and so does a unit whose note failed to build or is still the template. When a unit is less than you
expect, the State column of `STATUS.md` says why.

## The site that every workspace builds

This is a **reading site**, not the atlas. The atlas of the large case
([riemann-proof-atlas](https://nasqret.github.io/riemann-proof-atlas/)) puts every declaration on a published map
of the mathematical literature and has an explorer, search and a chapter panel; that is a separate bundle, and it
is not in this skill yet. Do not call the reading site "the atlas"
when you report, and do not tell the owner the atlas exists for a workspace until it does.

Two rules for the atlas are already decided and bind whoever builds it: the
paper map is fetched from its source, at its pinned revision, into a cache on the machine when a site is built,
and is never committed to the skill or to a workspace; and a built site carries its own copy of the paper data
(about 144 MB whatever the size of the artifact). The paper map's repository declares no licence: publishing a
site that carries it is the owner's decision each time.

`rb.py site` writes `site/` (or `--out DIR`): plain files, no network, every asset vendored (KaTeX, PDF.js, the
typefaces of the notes, with their licences: `assets/vendor/NOTICE.txt`). Build it after every note and every checked
dossier, and tell the owner where it is. The reading pages need http because PDF.js does (the site carries
`serve.sh`, and GitHub Pages works as it is); opened as a file, a reading page falls back to the browser's own PDF
viewer. It holds:

- **the front page and the chapters** (`index.html`, `chapter-N.html`): the chapters and the reading order of the
  notes come from `book_outline.outline(ws)` (`readback.json` "book", else the handout's builder, else one chapter
  per unit with notes); the units that belong to no chapter stand apart as the background library. The front page
  also lists the final theorems and their axioms when `reading/ledger/kernel-reach.json` exists;
- **reading mode, a page per note** (`note-<slug>.html`): the note's PDF drawn by PDF.js, every statement and every
  LEAN line of it clickable on the pages. Choosing one shows beside the pages its reading in words, its structured
  proof (the tree, from the proof's own page) or its Lean text (the whole declaration, the statement marked).
  Keys: `j` `k` move between statements, `+` `-` `0` zoom, `Esc` closes the list. The choice is in the address
  (`#at=i-<item>&k=<key>`), and a `hashchange` inside an open note moves to the statement;
- **proof mode, a page per structured proof** (`proof-<unit>-<file>.html`): the tree of steps beside the numbered
  Lean lines, the chosen step's lines marked. Keys: up and down or `j` `k` move, left and right or `h` `l` fold,
  Enter shows the lines; a step has an address (`#s-<id>`), a line has one (`#L33`);
- **a page per unit**: its declarations with their Lean statements (the exact statement range when a receipt
  gives one), what it takes for granted, where it is used, the result of the check. A member that a dossier
  attaches to a unit is owned by that unit (the folder `132-a` is part of unit `132`); a declaration quoted from
  another unit is read from its owner's receipt or from `reading/statement-ranges.json`; an anonymous declaration
  (an `instance`) is shown as `(anonymous)`;
- **the Lean source** (`source.html`, `src-<module>.html`), every file with line anchors, and `proofs.html`,
  the index of the structured proofs; `about.html` with the artifact's own licence files and the software's.

A statement has one resolved page: its place on the pages of its note (the reading mode's, not the concordance's),
its structured proof, its source line. When the two page numbers disagree the command says how many statements took
the reading mode's.

How the reading mode finds its places: the statements from the PDF's named destinations (`pdfinfo -dests`) through
`reader.json`; the LEAN lines by their position in the text of the pages (`pdftotext -bbox`), the k-th one being
the k-th `\leanline` of the LaTeX source. When the counts differ no LEAN line is marked and the command says so:
then a `\leanline` was written by hand without the macro, or the word LEAN stands in small type elsewhere. Without
poppler the pages are still drawn (at the size of A4) and the statements are listed, without marks on the pages.

Optional parts (every one may be absent; the site then says so and shows the plain text):

- **the typeset overlay** `book/site/claims-tex/<unit>.json` rewrites the texts of structured-proof steps,
  proof summaries, dossier summaries and member texts with TeX that KaTeX draws in the browser. An entry is used only
  when its formulas render, its delimiters balance and it keeps every word of four or more letters of the original.
  Format, rules and the tools (`claims_overlay.py check`, `lint`, `polish`): `overlay.md`;
- **the edition stamp** `stamp.json`, copied to the site root, shown in the header of every page:
  `{"edition": 34, "date": "2026-11-30", "commit": "<sha>", "editions_url": "…", "commit_url": "…"}` (only `edition`
  is required). Without the file no stamp is shown;
- **the lede** of the front page, one sentence that completes "The Lean artifact REPO, edition E, at commit C …".

Where these are named: `readback.json`,

    "site": {"overlay": "book/site/claims-tex", "stamp": "stamp.json", "lede": "ends in the theorems A and B"}

all three optional, paths relative to the workspace (defaults as shown; the lede has none). The chapters come from
the "book" key of the same file (`book_outline.py` explains it).

Besides the pages, the site writes:

- `declarations.json`, always (schema `readback/declarations/1`), the index that other sites link into. Paths are
  relative to the file. Shape:

      {"schema": "readback/declarations/1", "made": "<UTC time>", "note": "…",
       "artifact": {"repository": "owner/name" | null, "edition": "…" | null, "commit": "<sha>" | null},
       "chapters": [{"numeral": "I", "title": "…", "href": "chapter-1.html", "notes": ["<slug>", …]}, …],
       "declarations": [{"id": "MODULE:LINE:COL", "name": "…" | null, "kind": "theorem", "module": "…", "line": 13,
                         "unit": "3" | null, "chapter": "I" | null, "source": "src-….html#L13",
                         "unit_page": "unit-3.html#m-…" | null, "proof": "proof-3-….html" | null,
                         "notes": [{"slug": "…", "title": "…", "label": "Theorem A", "page": 1,
                                    "href": "note-….html#at=i-…&k=…"}, …]}, …]}

- `site.json` (schema `readback/site/1`): the counts, which `rb.py site` prints (statements and LEAN lines placed on
  the pages, texts typeset from the overlay, internal links and broken ones, size); `README.md`, `serve.sh`.

Checks that the build runs for itself: every `href`, `src` and `url()` that points inside the site resolves (0 broken is
the rule: `site_pages.py --check-links DIR` repeats it on a built site), no page asks another host for anything.
Publishing the site anywhere is the owner's decision; run `rb.py leakscan` on it first.

## The proof in layers

`rb.py site` also writes `site/layers/` (`scripts/layers.py`; `rb.py layers` builds it alone, `--no-check` skips the
KaTeX check). A reader starts at the root theorem and goes down through what each proof quotes, as deep as they like.
The first pane is the root; each result its proof quotes opens beside it, one layer deeper, and earlier panes stack
to the left as narrow spines. A depth gauge, a map of all layers, search, hover cards and the reader's own marks and
notes (kept in the browser, exported as Markdown or JSON) complete it.

- **Layer.** A result is in layer k when the shortest chain of quotations from the root down to it has k steps.
  "Quotes" means: the note's proof cites it (a `\ref`, a plain "Theorem A", an "Input N" resolved to where the input is
  proved), or the formal proof uses it. The second kind comes from the steps' `uses` in the structured proofs and,
  when the workspace has it, from the reader's kernel export (`reading/ledger/owner-edges.json.gz`, edges between
  declarations with their kinds; `readback.json` "layers": {"edges": PATH}). Definitions, settings and conventions are
  not layers; they open as hover cards.
- **Root.** The first root of the kernel export (`reading/ledger/export-deps.json.gz`) when it exists; else the first
  result of the root module that a note states; else the result of the notes that no other quotes and that reaches
  most. `readback.json` "layers": {"root": "slug/label"} overrides it.
- **The bottom.** Declarations of the background library (units outside the book's chapters, as on the front page) are
  leaves: shown with their Lean text, never opened further. When the workspace has a catalogue of quoted results
  (`book/plan/catalogue/part-*.json`: rows `{file, area, known_result, declarations: [{name, kind, class, says,
  reference, place, relation, note}]}`; "layers": {"catalogue": DIR}), its texts and literature are shown, and a
  typeset overlay of them (`book/site/catalogue-tex.json`: `{"schema": "readback/catalogue-tex/1", "texts": {first 16
  hex digits of the SHA-1 of a text: its TeX}}`; "layers": {"catalogue_tex": FILE}) replaces a text that it covers.
  The literature links are searches (zbMATH Open, Google Scholar), never guessed addresses.
- **Fields.** "layers": {"fields": [{"name", "msc", "notes": [slug, ...], "modules": [module prefix, ...]}]} colours
  the map by field of mathematics (at most eight, in the reference palette's order; the longest module prefix wins)
  and names the field on every pane.
- **What is read from a note.** The statements and proofs of the note's TeX, typeset with KaTeX from the note's own
  macros (`data.tex`, the preamble, its `\input` files; a notation that the spec gives is made from the spec when the
  note has not been built). Recognised: the theorem-like environments, statement boxes (`\statement{..}{\phantomsection
  \label{X}\textbf{Theorem A} (title). …}`), inputs (`\inputhead`, `\inp{N}\label{X}`, `\item\label{i:…}`), proofs
  after their statement or titled "Proof of Theorem A", and a section titled "… proof of Theorem N", whose prose
  is the proof with each statement in it as a step. A notation macro of a defined function carries `\htmlData`, so
  hovering over the symbol shows its definition. Macros that KaTeX cannot take (an `\ifx` test, a skipped argument)
  are expanded before it.
- **Checks.** Every formula is rendered with the vendored KaTeX (node) and the note's macros; `report.json` lists the
  failures, the inputs whose proof is not found, and the counts per layer and field.
- **Reading it.** A preview opens only when the pointer rests: 300 ms on a symbol or a reference, 520 ms on a row of
  a list or a dot of the map. It opens beside the visible pane, or else below or above its anchor, never on the text
  it explains. It closes when the pointer leaves it or the text scrolls; *Pin* keeps it, and a pinned card can be
  dragged. Esc closes the top card; *Previews* (P) turns them off, and the choice is kept in the browser. The bar has
  back and forward along the reader's path, the theorem (Home), the previous and next pane (arrow keys), and *Link*,
  which copies an address that opens the same panes. *Go deeper* (G) on each pane opens a quoted result not read yet,
  preferring one whose proof quotes further results, then one in the next layer, then the order of the text.

## A site on three levels, for a large artifact

For an artifact with hundreds of units the built site is the start, not the end. The design that worked:

**Journeys** (test each by hand on every release):
1. *From the statement to a line of Lean.* Final theorems → one theorem → the component or chapter that carries
   it → its note → a lemma → its structured proof → a step → the Lean lines, marked. At most eight choices;
   every screen shows the trail and one control that goes up.
2. *From a line of Lean upwards.* A declaration names its chapter, its place in the note, its structured proof,
   what uses it, up to a final theorem.
3. *Taking for granted.* A chapter lists what it takes for granted, each as a statement in words with its
   state ("proved in chapter N; note published / structured proofs / not read"). The reader goes on without
   opening it, or opens it and returns by the trail.
4. *The whole proof.* A reading order of chapters in which each comes after what it takes for granted.
5. *On the map.* Chapters are regions; choosing one fades the rest and shows its outline: a small graph of what
   it proves and takes for granted.
6. *Nothing rots.* An address made today opens the same thing after the next version, or names its successor.

**Addresses.** Everything a reader sees is in the address (`#chapter=…`, `#theorem=…`, `…&step=…`); back and
forward restore it.

**The reader view.** The note's PDF on one side, the declarations and proof steps on the other, joined by
`reader.json` and by annotation records that pin the PDF by its hash. A step shows its claim, what it uses, the
typed fact and the numbered Lean lines.

**States come from published data**, not from the release being built: whether a note exists is read from the
published reader indexes, so a card never says "no note yet" about a declaration that a note treats.

## Interface rules that prevent "slop"

One shell on every page (same header, same names for the same destinations); one set of values (colours,
type scale, spacing in one file); one implementation of each part, above all **one Lean preview**: the shipped
monospace font, real line numbers, `white-space: pre` with a wrap switch that breaks at spaces and indents the
continuation, never `overflow-wrap: anywhere` on code, the full line range, copy actions. Photograph the pages
before changing them; compare in three browser engines at two widths; allow no changed pixel inside a code box.

## Testing a release candidate

- the journeys, by hand, in a real browser; say which width and browser, and what was not tested;
- the files: list the tree of the published commit, fetch every served file, compare hashes;
- the data: recount proofs, steps, leaves and quoted lines in what is served and compare with `check.json`;
- compare every quoted Lean text with the pinned source;
- a scan for private strings (`rb.py leakscan`);
- verdict through the mailbox with labels; production only after the owner's word.
