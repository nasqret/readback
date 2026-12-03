# Changelog

## 0.11.2 (2026-12-03)

**Fixed** (the proof in layers)
- A theorem whose body is set in italics and holds a list showed every item one word per line. The italic group was
  assembled inline, so the list stood inside `<p><em>`; the browser closed the paragraph there and opened the `<em>`
  again inside each item, before its label, and the item's grid put everything into the label's column. A styled group
  or argument (`{\itshape …}`, `\emph{…}`, `\textbf{…}`, …) that holds a list or a display is now a block that
  carries the style (`sty-it`, `sty-bf`, `sty-tt`), and a test guards it. In the large case 29 results of 12 notes
  were affected.
- Since 0.11.1 the punctuation after an inline formula could start a line of its own. A formula and its punctuation
  stay together again; only a formula wider than its line may break between its terms, measured when it is drawn and
  again after a resize.
- A wide display inside a list item scrolls in its own box instead of widening the list.

## 0.11.1 (2026-12-03)

**Changed** (the proof in layers, `assets/layers/`; `references/map.md`, "Reading it")
- Previews no longer cover what they explain. A card opens only after the pointer rests (300 ms on a symbol or a
  reference, 520 ms on a row or a dot), beside the visible pane, else below or above its anchor. It closes when the
  pointer leaves (with a grace period on the way to the card) or the text scrolls. Cards can be pinned, closed and,
  when pinned, dragged; Esc closes the top one; *Previews* (P) turns them off, kept in the browser.
- A smoother descent: eased scrolling of the stack, stopped by the reader's own wheel, touch or click; no slivers of
  covered panes; a new pane slides in with its header at once, and its data is fetched while the pointer rests on its
  reference.
- Buttons: back and forward along the path, the theorem, previous and next pane, previews, and *Link* (copies the
  address of the open path). *Go deeper* opens the next quoted result not read yet, preferring one whose proof quotes
  further results, then one in the next layer. Short confirmations appear as toasts.
- On a phone the bar wraps and keeps its main buttons; equation numbers keep their room beside a long display; a long
  formula inside a no-wrap wrapper breaks between its terms.

**Fixed**
- `scripts/layers.py`: `\rule` (a strut or a drawn box, as in a custom end-of-proof sign) is skipped when a note's
  TeX is read, instead of leaving its dimensions in the text.

## 0.11.0 (2026-12-02)

**Added**
- The proof in layers (`scripts/layers.py`, `assets/layers/`, `rb.py layers`, built by `rb.py site` into `site/layers/`):
  start at the root theorem and go down through what each proof quotes, one layer at a time. Stacked panes, a depth
  gauge, hover cards for references, symbols (definitions), equations and citations, a map of all layers coloured by
  field of mathematics, search, the structured proof and the Lean text of each statement, the library at the bottom with
  its literature, and the reader's own marks and notes (kept in the browser, exported as Markdown or JSON). Every formula
  is checked with KaTeX. `references/map.md`, "The proof in layers".
- The reading site links to it from its navigation and front page.

**Fixed**
- The workspace's `.gitignore` template said `site/`, which also ignored `tools/site/`; it says `/site/`, and `rb.py
  upgrade` rewrites the old line.

## 0.10.1 (2026-11-30)

**Fixed** (found by the public self-test, which runs Python 3.10 without poppler or LaTeX)
- `rb.py book`: counting the pages of a note PDF no longer needs poppler; it uses `pdfinfo` when present, else pypdf,
  else a count of the page objects.
- `rb.py web`: edition dates with a final `Z` are read on Python 3.10 as well.

## 0.10.0 (2026-11-30)

Four components ported from the large case (the grh-compact workspace) and wired into `rb.py`.

**Added**
- `rb.py book`: the book (handout) engine, `book_build.py` and `book_links.py`. Chapters and note order from
  `readback.json` "book" (`book_outline.py`); front and back matter, hooks, links restored with `newpax` and checked
  (pypdf), continuous page numbers, chapter PDFs. `references/book.md`.
- `rb.py reading [--light]`, `--survey`, `--report`: the reading edition and the light edition
  (`reading_build.py`, `reading_tex.py`, `reading_light*.py`, `reading_survey.py`, `assets/reading/`); the policy is
  data. The light edition's bounded exception to the signature rule is in `references/reading.md`. The build refuses to
  start with less than 2 GiB free (`READING_MIN_FREE_GIB`).
- `rb.py notation extract|check|report|pointers|slices|letters|all`: the notation graph (`scripts/notation/`),
  five invariants, forward pointers. `references/notation.md`.
- `rb.py web build|import|figure|screenshot|readme|render|publish-template|config`: the project website
  (`scripts/web/`, `assets/web/`, `examples/web-grh-compact.json`). Experimental. `references/web.md`.
- `rb.py claims check|lint|polish`: the typeset overlay of the site's claims (`claims_overlay.py`,
  `references/overlay.md`).
- The browsable site: reading mode (PDF.js beside the structured proof or Lean), proof mode, KaTeX overlay, one page per
  statement, vendored KaTeX and PDF.js (`site_pages.py`, `source_ranges.py`, `assets/site/`, `references/map.md`).
- `rb.py mail send --payload` may be repeated.
- Lessons in `references/traps.md`: Chrome over the DevTools protocol, shared regression copy, disk margins, watchers.

**Changed**
- `rb.py book` is now the new engine; the experimental assembly of 0.9 is removed. Its counts moved from
  `book/counts.tex` to `book/generated/rb-counts.tex`; the macro names (`\rbNotes`, `\rbUnits`, ...) are kept. Without a
  `"book"` section of `readback.json`, every unit that has notes is one chapter, and the summary is still
  `book/summary.tex`.
- `rb.py init` and `rb.py upgrade` copy every new script and package (`notation/*.py`, `web/*.py`, not the
  examples) and every asset folder (`site` with `vendor/`, `book`, `reading`, `web`) into `tools/`.
- `make selftest` runs every test in `tests/`.
- `web/util.py` and `web publish-template` also work from a workspace's `tools/` (the web templates are copied into `tools/web/`).
