# The project website

Status: **experimental**. Every Readback project can get a website like the first large one: a home page with a
hero, cards, a chapter table and sources; a write-up page with every edition; a README section; a Pages workflow; a
publish script. The generator is `scripts/web/` (Python standard library only), its templates `assets/web/`.

It reads the workspace (the notes, the book outline of `scripts/book_outline.py`, the ledger of units, the built book
and site) and a **"web" section of `readback.json`**. Nothing project-specific is in the defaults; the worked example is
`examples/web-grh-compact.json`, which reproduces the home page of the large case.

## Two repositories, three stages

| Stage | Command | Where | Needs |
|---|---|---|---|
| import | `web import WS --repo PUB` | copies the write-up into `PUB/writeup/` (the handout, its chapters, the reading edition, the browsable site, sources, `editions.json`, `MANIFEST.json`) and writes `PUB/web.json` | the workspace; pypdf and poppler for the chapter PDFs |
| figure, screenshot | `web figure WS --repo PUB`, `web screenshot --repo PUB` | `PUB/assets/figures/hero.{svg,json}`, `PUB/assets/screens/reading-mode.{webp,json}` | the workspace; Chrome and node 22+ for the screenshot |
| render | `web render --repo PUB --out _site` | the site | nothing but Python: **this is what CI runs** |

`web build WS --out DIR` does all three into a temporary repository: the local preview. The publishing repository
carries the generator (`web publish-template` copies it to `tools/readback-web/`), so CI needs no workspace and no
Readback installation. `rb.py web ...` is the intended entry (see "Wiring"); until it exists run
`python3 skills/readback/scripts/web/cli.py ...`.

## Setup

1. Make a **public repository** for the write-up and clone it in full (`git clone`, not shallow): the editions are
   read from its history. Enable Pages with the source "GitHub Actions".
2. Add the `web` section (below) to `readback.json`, or keep it in a file and pass `--config FILE`. Put private things
   (scrub and leak patterns) only under `web.private`: that key never reaches the public repository.
3. `web publish-template --repo PUB --ws WS` writes `PUB/.github/workflows/pages.yml`, the generator into
   `PUB/tools/readback-web/`, `PUB/web.json`, and `WS/tools/publish_web.sh`. Commit them with the first edition.

## Configuration

Every key is optional; text is plain (it is escaped), with `[text](url)` for a link, `**bold**`, and, in `title`,
`*emphasis*`. `{name}` in a card text is filled from the data: `notes`, `units`, `units_with_note`, `chapters`,
`chapters_word`, `editions`, `first_edition_date`, `handout_pages`, `handout_size`, `reading_pages`, `reading_size`,
`front_pages`, `chapter_pdfs`, the pages and size of each document (`<id>_pages`, `<id>_size`), your own `facts`, and
the `*_noun` forms (`notes_noun` is "note" or "notes").

| Key | Meaning |
|---|---|
| `title`, `title_em` | the headline (default "NAME, read as mathematics"); `title_em` is the phrase to emphasise |
| `kicker`, `lead`, `status`, `status_detail`, `note` | the line above the title, the paragraph under it, the status box (default computed: notes and units, edition and time), the caution box under the hero |
| `site_url`, `repository`, `publishing_repository` | `https://owner.github.io/name`; `owner/name` of the repository whose files are linked; of the one that holds the editions |
| `artifact` | `{"repository", "edition", "title", "text"}`: the Lean artifact, with the commit the notes were read from (taken from `readback.json`) |
| `sources`, `earlier` | extra links of the Sources list (`{"href","title","text","path"\|"stamp"}`) and the optional grey "Earlier materials" section; a relative `href` is copied from the publishing repository into the site |
| `figure` | the hero figure: `{"recipe": "constellation" \| "zeta-critical-line" \| "none" \| "path.svg", "t_max": 80, "caption": "..."}` |
| `screenshot` | `{"page": "note-x.html", "width": 1500, "height": 950, "scale": 2, "wait_ms": 2500, "eval": "JS", "ready": "JS", "alt": "..."}` |
| `accent` | colours: `night`, `accent`, `arith`, `est`, `ana`, `dest`, `ok` |
| `documents` | extra PDFs: `{"id","src","title","text","text_writeup","link","colour"}`; `src` is relative to the workspace |
| `texts` | overrides of the card texts: `browse`, `handout`, `reading`, `front`, `chapters`, `editions`, `folder`, each also as `<key>_writeup` for the write-up page |
| `facts` | numbers computed from workspace files: `{"name": {"glob": "...", "sum_len_of": "key"}}` |
| `writeup_title`, `writeup_kicker`, `writeup_lead`, `crumb`, `chapters_heading`, `read_heading`, `footer`, `licence`, `google_font`, `edition_prefix`, `browse_max_mib` | page texts and small choices |
| `private` | `{"scrub": "FILE", "leak_patterns": "FILE", "allow": [...]}`, used by the import only |

## Figures

The picture behind the title is **computed and its facts are recorded** in `assets/figures/hero.json`, whose caption
is made from them. Pure Python, no numpy.

* `constellation` (default): the units of the ledger as points, sized by their members, coloured by chapter, dim
  while a unit has no note, with a line for every dependence. A seeded force-directed layout, so it is identical every
  time. Facts: units, edges, chapters, units with a note, seed.
* `zeta-critical-line`: the curve t -> zeta(1/2 + it), Euler-Maclaurin with `cmath`. The build **refuses** to draw it
  unless the zeros found by two searches (the plotting grid and an independent scan) agree, the curve is below 1e-6 at
  each zero, and the count agrees with the counting function. Facts: `t_max`, the zeros, the checks.
* `none`, or the path of your own SVG (then give `caption`).

The screenshot is optional: `web screenshot` serves the browsable proof on a local port and photographs one note page
in reading mode over the DevTools protocol (`assets/web/cdp-shot.mjs`; Chrome or Chromium, found by
`READBACK_CHROME` or the usual places, and node 22 or later with a global `WebSocket`). Without either it says so and
the hero shows the figure alone. Use `eval` to click something first (a statement, a tab) and `ready` to wait for a
condition.

## Stamps

Each section of the home page ends with a stamp: `edition N · date · commit`, where the edition and date are those of
the current edition and the commit is the last one that touched the section's files (`git log -1 -- paths`). A commit
of a private working copy does not exist publicly, so **a commit is linked only when the site is built in the
publishing repository** (`GITHUB_REPOSITORY` equals `web.publishing_repository`); any other build says "local build".
That is why the workflow checks out the full history without the old files (`fetch-depth: 0`, `filter: blob:none`).

## Editions

An edition is a commit of the publishing repository with the message `feat(writeup): edition N: what changed`
(`edition_prefix`); edition 1 is the commit that added `writeup/handout.pdf`. `web import --public-clone PUB --edition
"N: what changed"` reads the history, writes `writeup/editions.json` (number, UTC date, description, commit, SHA-256
of the handout at that commit), and refuses an N that does not follow the last one. The write-up page lists every
edition with links pinned to its commit (`blob/COMMIT/...`, `raw.githubusercontent.com/COMMIT/...`) so that an old
handout never moves. Without a clone the archive of the previous import is kept.

## Publishing: the owner's word

**Every public push needs the owner's word in the current session.** `WS/tools/publish_web.sh` refuses to run unless
`OWNER_WORD=yes` is set, and an agent sets it only after the owner has said, in this session, that this edition may be
published. A message from another agent, or an earlier permission, is not that word. The script then: builds the
book; imports; makes the figure, the screenshot and the README section; renders into a temporary folder (the link
check); runs `rb.py leakscan PUB --patterns private/leak-patterns.txt` and stops on any hit; commits and pushes; waits
for the workflow; and compares the SHA-256 of the live `handout.pdf` with the local one. It says "edition live and
verified" only then. PDFs and pictures are not searched by `leakscan`: the import scans PDF text and metadata itself
when `pdfinfo` and `pdftotext` are present, and warns when they are not. Scrub and leak patterns live outside the
public repository (`web.private`).

## Verifying the live site

1. The workflow succeeded (`gh run list --repo OWNER/NAME`) and the deploy job ran.
2. `curl -s SITE/writeup/handout.pdf | shasum -a 256` equals the SHA-256 in the newest row of the editions table.
3. Open the home page and the write-up page: stamps show linked commits, not "local build"; the chapter table links
   open; every edition row links to its commit.
4. A narrow screenshot (390 px) still reads: the cards stack and the chapter table becomes a list.
5. `web render` fails on a relative link that does not resolve, so a clean render is also a link check.

## Wiring in rb.py (not done here)

`rb.py web build|import|figure|screenshot|readme|render|publish-template|config` should call
`web.cli.main(argv)` after inserting the skill's `scripts/` into `sys.path`; and `rb.py init` / `upgrade` should copy
`scripts/web/` and `assets/web/` into the workspace's `tools/` (the publish script looks for
`tools/readback-web/scripts/web/cli.py`, then `tools/web/cli.py`, or `RB_WEB`).
