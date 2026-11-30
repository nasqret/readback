# The book: assembly, links, page numbers, chapter PDFs

`scripts/book_build.py` (`rb.py book`) puts the built notes into one PDF, in the order of the argument, with a
front matter and a back matter that the writer provides. It replaces the experimental assembly of the first
versions. The reading and light editions (`references/reading.md`) are made from this book's generated files.

```
python3 tools/rb.py book [--dir DIR] [--name NAME] [--front FILE[=TITLE] ...] [--after-contents FILE[=TITLE] ...]
                         [--back FILE[=TITLE] ...] [--preamble FILE] [--titlepage FILE] [--hooks FILE]
                         [--no-pdf] [--no-checks] [--chapters] [--strict-notes]
```

`--dir` is the book's folder (default `book`), `--name` the name of the PDF (default `book`, or `name` of
`book.json`). Standard library only; LuaLaTeX with latexmk for the PDF, poppler (`pdfinfo`, `pdftotext`) for the
counts and the checks; **pypdf**, when installed, for the link check, the chapter PDFs and the light checks. Without
pypdf the book is built and the checks that need it are reported as "not run", never as passed.

## What it assembles

1. **The outline.** `book_outline.outline(ws)` says which chapter a unit belongs to and in which order its notes are
   read: `readback.json` key `"book"` (`title`, `chapters: [{numeral, title, units}]`, `note_order: {unit: [slug, ...]}`),
   else one chapter per unit that has notes. Nothing else parses a builder.
2. **The notes.** A note is included when its last build (`rb.py note`) reported no problem, or only overfull lines
   (a line that overruns the margin by a few points: its mathematics passed every gate; `--strict-notes` refuses
   these too). A note that is not built is left out and listed, with the reason, in the output and in
   `<name>-report.json`; a built note that no chapter names is reported as a warning.
3. **The units.** Each chapter opens with its units, one line each, with the state by the one rule of `rb.py status`
   (`note`, `proofs`, `dossier`, `unread`): a unit without a note is shown in grey with its true state, never hidden.
   The line says how many declarations the unit has; a hook may add facts (below).
4. **The counts.** Every number the book prints is a macro of `generated/rb-counts.tex`, computed at build time:
   `\rbUnits`, `\rbUnitsWithNote`, `\rbMembers`, `\rbStructuredProofs`, `\rbSteps`, `\rbNotes`, `\rbNotePages`,
   `\rbModules`, `\rbLines`, `\rbDeclarations`, `\rbSorry`, `\rbPin`, `\rbPinShort`, and the counts of the units of the chapters
   (`\rbChapterUnits`, `\rbChapterUnitsNote`, ..., `\rbChapterMembers`). Never type a count; a number that is not there is
   computed by a hook.

## The files of the book's folder

All are optional; the generated ones are in `DIR/generated/` and are rewritten at every build.

| file | role |
|---|---|
| `book.json` | `{"title", "name", "preamble", "macros": [...], "titlepage", "titlebox", "front": [{"file","title"}], "after_contents": [...], "back": [...], "hooks", "strict_notes"}` |
| `summary.tex` | front matter before the contents, when `front` is not given. Written last. Without it a placeholder says so |
| `overview.tex` | after the contents, when `after_contents` is not given |
| `titlepage.tex` | the `titlepage` environment, when the generated one is not enough (`titlebox` replaces only its status box) |
| `preamble.tex` | replaces the default design (fonts with fallbacks, colours, hyperref); the macros of `book-macros.tex` stay |
| `hooks.py` | the project-specific parts (below) |
| `generated/chapters.tex` | the chapters (`\handoutchapter`, `\unitentry`, `\includenote`) |
| `generated/rb-counts.tex`, `generated/preamble-stack.tex`, `generated/titlepage.tex`, `<name>.tex` | counts, the preamble the editions of the reading input too, the title page, the main file |

Front matter is a file of ordinary LaTeX; the macros of a note's preamble (`\m`, `\kw`, the theorem boxes) are not
available there, so write formulas with `$...$`. Each front or back entry gets a heading, a bookmark and a table-of-contents
line from its `title`; the file holds only the body. A file may `\input{generated/...}` what a hook produced.

**Hooks** (`hooks.py`, plain Python, all three functions optional, `ctx` is a dict with `ws`, `dir`, `outline`, `included`,
`rows`, `data`, `rb`):

* `pre_build(ctx)`: run the project's own generators before the book is written. A catalogue of quoted results, a
  record of checks, a summary of Lean's own dependency analysis are projects' business, not the skill's: the generator
  writes `generated/catalogue.tex` and the like, and a `back` entry puts it into the book.
* `unit_facts(ctx, unit_id, row) -> [str]`: further facts for a unit's line (for instance "1,947 proof lines"). Plain
  text; the builder escapes it.
* `counts(ctx) -> {name: tex}`: further macros, written as `\newcommand{\name}{tex}` into `rb-counts.tex`.

The example of a project that uses all of them is the regression of this skill on the grh-compact workspace
(`book.json`, `hooks.py` with a catalogue and a record of checks as back matter); the tiny example is
`assets/reading/example/`.

## Links

Every note is included by `pdfpages` (`\includepdf[pages=-,link,linkname=note:SLUG,addtotoc=...]`), unchanged: a chapter is
never edited in the book; fix the note and rebuild. pdfpages alone loses the note's own links, so each note is also
written to `<slug>.newpax` by `newpax` (`\directlua{require("newpax").writenewpax(...)}`) and its destinations and
annotations are restored on the book's page, with `pdflinkmargin=0pt`. The macro is `\includenote{pdf}{title}{note:slug}` of
`assets/book/book-macros.tex`.

**The check** (`book_links.check_note_links`, pypdf): for every page of every included note, the page's links are
compared with the links on the book's page, link by link: each clickable rectangle, transformed by the matrix at which
pdfpages drew the page, must be within 0.5 pt of the book's, goes to the same destination (an internal destination is
the corresponding page of the same note; an external link is the same URI), and the destination point is displaced by
less than 0.5 pt; no link may be added. It raises on the first fault and otherwise returns
`{"notes", "included_pages", "handout_pages", "external_links", "internal_links", "max_rectangle_error_pt",
"max_destination_error_pt"}`; the counts are in `<name>-report.json`. `python3 scripts/book_links.py BOOK.pdf NOTE.pdf ...`
runs it alone.

## Continuous page numbers

The default. The book counts every page once: **printed number = PDF page label = PDF page number**. The page counter is
1 on the title page and 2 on the page after it (`\titlepage` and `\endtitlepage` are patched). A note keeps its own running
number "k / n" at the bottom centre; on the book's page that number is covered by a white box and the book's own number is
printed in its place, and the note's number moves, small and faint, to the bottom right as "note p. k/n" (k counted
within the included file, n its page count read from the file by Lua at inclusion). It is `pagecommand*` and
`picturecommand` of `\includepdf` in `\includenote`; the geometry (a 30 mm by 5.5 mm box at 90 mm, 12.5 mm; the number at
105 mm, 15 mm) is that of the note template of the skill: a project whose notes print their number elsewhere changes
`\notepagenumbers` in its own macros file.

**The check** (`book_links.check_page_labels`): the PDF page labels are `1, 2, 3, ...`; and the number printed at the foot of
every page is the page's own. The printed number is read as the last word, in the order of the content stream
(`pdftotext -raw`), of the strip at the bottom centre: the book's number is drawn after the note's page, so it is the
last. The title page has none. The result is `{"pages", "labels_equal_index", "printed_equal_label", "printed_none_found",
"printed_other"}`; `printed_other` must be 0.

## Chapter PDFs

`--chapters` cuts the finished book at the top level of its outline (the entries titled `I. Title`, which
`\handoutchapter` makes) into `<name>-chapters/`: `front-matter.pdf`, `I.pdf`, `II.pdf`, ..., `back-matter.pdf`. Each piece
keeps its part of the outline, its page labels are the printed numbers of the whole book (a chapter that starts on page
313 is labelled 313), and a link into another piece is dropped by the cut (a site's importer may turn it into a link to the
site). The pieces add up to the book's pages, which `rb.py reading` checks. The cut is `book_links.cut_chapters`.

## Reading it in a regression

To test a change of this builder on a large workspace, build the book under another name (`--name x-rb`), and compare with
the book that exists: the page count (front matter and back matter change it, the notes do not), the page labels, the link
counts, and `generated/chapters.tex`, which should be byte for byte the old one. Delete the large PDFs afterwards.
