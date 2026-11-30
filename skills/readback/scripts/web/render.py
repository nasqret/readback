"""Render the site from a publishing repository: <repo>/writeup/ (the import), <repo>/assets/ (figure, screenshot) and
the web configuration. No workspace is needed, so the same code runs in CI.

    out/index.html            the home page: hero with the figure and the screenshot, cards, chapter table, sources
    out/writeup/index.html    the write-up page: the current edition, the chapter table, every edition with its
                              commit-pinned links and the SHA-256 of its handout
    out/writeup/...           the files of the current edition
    out/assets/screens/       the screenshot of the reading mode

Stamps (edition, date, commit) come from git in the public build and say "local build" otherwise. The build fails when a
relative link of the home page or of the write-up page does not resolve inside the site.
"""
from __future__ import annotations

import re
import shutil
import string
from pathlib import Path

from . import figures
from .stamps import Stamper
from .util import ASSETS, day, esc, fill, jdump, jload, mb, plain, rich, short_date, when


class _Safe(dict):
    def __missing__(self, key):
        return "{" + key + "}"


def sub(text: str, values: dict) -> str:
    """str.format with the values of the data; an unknown name or a bad format is left as written."""
    try:
        return string.Formatter().vformat(text, (), _Safe(values))
    except (ValueError, KeyError, IndexError, TypeError):
        return text


def css(cfg: dict) -> str:
    a = cfg["accent"]
    root = ":root { " + " ".join(f"--{k}:{v};" for k, v in a.items()) + " }\n"
    return (ASSETS / "site.css").read_text(encoding="utf-8") + root


def font_links(cfg: dict) -> str:
    f = cfg.get("google_font")
    if not f:
        return ""
    fam = esc(str(f).replace(" ", "+"))
    return ('<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" '
            'href="https://fonts.gstatic.com" crossorigin>\n'
            f'<link href="https://fonts.googleapis.com/css2?family={fam}:wght@400;500;600;700;800&display=swap" '
            'rel="stylesheet">\n')


def card(colour: str, title: str, text: str, links: list, stamp_html: str) -> str:
    first = esc(links[0][0])
    go = "".join(f'<a href="{esc(h)}">{esc(t)} →</a>' for h, t in links)
    return (f'<div class="card" style="--c:var(--{colour})"><h3><a href="{first}">{esc(title)}</a></h3><p>{esc(text)}</p>'
            f'<div class="go">{go}</div><p class="stamp">{stamp_html}</p></div>')


class Site:
    """Everything a page needs, computed once from the import."""

    def __init__(self, repo: Path, cfg: dict, env=None, extra_root=None):
        self.repo = Path(repo)
        self.extra_root = Path(extra_root) if extra_root else None      # where else a linked local file may be found
        self.cfg = cfg
        self.wu = self.repo / "writeup"
        self.man = jload(self.wu / "MANIFEST.json")
        self.eds = jload(self.wu / "editions.json")
        if not self.man or not self.eds:
            raise SystemExit(f"web: {self.wu}/MANIFEST.json or editions.json is missing; run `web import` first")
        self.stamper = Stamper(self.repo, cfg.get("publishing_repository"), env)
        self.cur = self.eds["current"]
        self.docs = self.man.get("documents") or {}
        self.reading = self.man.get("reading")
        self.browse = self.man.get("browse")
        self.chapters = [c for c in self.man.get("chapters") or []]
        self.numbered = [c for c in self.chapters if c.get("numeral")]
        self.url = f"https://github.com/{cfg['repository']}" if cfg.get("repository") else None
        self.pub = cfg.get("publishing_repository")
        notes = self.man.get("notes") or []
        with_note = {n["unit"] for n in notes}
        units = self.man.get("units") or []
        self.values = {"notes": len(notes), "units": len(units) or len(with_note), "units_with_note": len(with_note),
                      "chapters": len(self.numbered), "edition": self.cur["edition"], **(self.man.get("facts") or {})}
        for key, d in self.docs.items():
            stem = key.rsplit(".", 1)[0].replace("-", "_")
            self.values[f"{stem}_pages"], self.values[f"{stem}_size"] = d["pages"], mb(d["bytes"])
        if self.reading:
            self.values["reading_pages"], self.values["reading_size"] = self.reading["pages"], mb(self.reading["bytes"])
        words = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve"]
        n_ch = len(self.numbered)
        self.values["chapters_word"] = words[n_ch] if n_ch < len(words) else str(n_ch)
        self.values["chapter_pdfs"] = len([c for c in self.chapters if c.get("file")])
        fm = next((c for c in self.chapters if c.get("part") == "Front matter" and c.get("pages")), None)
        if fm:
            self.values["front_pages"] = fm["pages"]
        self.n_eds = len(self.eds["editions"]) + (0 if self.cur.get("commit") else 1)
        self.first = self.eds["editions"][0]["date"] if self.eds["editions"] else self.cur["date"]
        self.values["editions"], self.values["first_edition_date"] = self.n_eds, plain_date(self.first)
        for k in ("notes", "editions", "chapters", "units"):
            self.values[k + "_noun"] = k[:-1] if self.values[k] == 1 else k

    def st(self, *paths, **kw) -> str:
        return self.stamper.stamp(*paths, edition=self.cur["edition"], date=self.cur["date"], **kw)

    def has_browse(self, name: str) -> bool:
        return bool(self.browse) and (self.wu / "browse" / name).is_file()

    def text(self, key: str, default: str) -> str:
        return sub(self.cfg["texts"].get(key, default), self.values)


def plain_date(stamp: str) -> str:
    return short_date(stamp).replace("&nbsp;", " ")


# ------------------------------------------------------------------------------------------------------ the cards
def doc_cards(S: Site, where: str) -> list:
    """The cards for the documents of the write-up, in the order of the reference site. `where` is "home" (links
    relative to the site root) or "writeup" (relative to writeup/)."""
    p = "writeup/" if where == "home" else ""
    cards = []

    def T(key, default):                      # a text of this page, else the shared one, else the default
        k = key + "_writeup" if where == "writeup" and key + "_writeup" in S.cfg["texts"] else key
        return S.text(k, default)
    h = S.docs.get("handout.pdf")
    dd = S.cfg["documents"]
    if where == "home" and S.browse:
        cards.append(("ana", "The browsable proof", T("browse", "{notes} {notes_noun} in the browser, each beside its structured "
                      "proofs and the Lean lines of its statements."), [(p + "browse/", "Browse the proof")], S.st("writeup/browse")))
    if h:
        links = [(p + "handout.pdf", "Read the handout (PDF)")]
        if S.numbered:
            links.append(("#chapters", "Chapter by chapter"))
        cards.append(("accent", "The handout", T("handout", "The whole reading in one PDF: {handout_pages:,} pages, "
                      "{handout_size}. Every statement links to the Lean lines it renders."), links, S.st("writeup/handout.pdf")))
    elif where == "writeup":
        pass
    if S.reading:
        light = S.reading.get("light")
        default = (("The same mathematics in lighter notation: each short symbol is introduced by a numbered convention "
                    "that writes its full form, and every use links to it. No links to the Lean source. " if light else
                    "The same text without the links to the Lean source. ")
                   + "{reading_pages:,} pages, {reading_size}. For reading from beginning to end.")
        cards.append(("est", "The reading edition", T("reading", default),
                      [(p + S.reading["file"], "Read the reading edition (PDF)")], S.st("writeup/reading")))
    front = next((c for c in S.chapters if c.get("part") == "Front matter" and c.get("file")), None)
    if where == "home" and front:
        lfront = next((c for c in (S.reading or {}).get("chapters") or [] if c.get("part") == "Front matter"), None)
        cards.append(("ok", "The summary and the overview", T("front", "The handout's front matter, {front_pages} pages: "
                      "the title page, the summary, the contents and the overview of the argument. Read it before a chapter."),
                      [(p + front["file"], "Summary and overview (PDF)")] + ([(p + lfront["file"], "Light version (PDF)")] if lfront else []),
                      S.st("writeup/chapters/front-matter.pdf")))
    if where == "writeup" and S.numbered and any(c.get("file") for c in S.numbered):
        cards.append(("arith", "Chapter by chapter", T("chapters", f"The same pages in {len(S.chapters)} PDFs: the front "
                      "matter, one PDF per chapter and the back matter. A link into another part opens that part at the "
                      "right page."), [("#chapters", "Choose a chapter")], S.st("writeup/chapters")))
    if where == "writeup" and S.browse:
        cards.append(("ana", "The browsable proof", T("browse", "Each note in the browser, beside the structured proofs "
                      "and the Lean lines of its statements."), [("browse/", "Open the browsable proof")], S.st("writeup/browse")))
    for d in dd:
        f = S.docs.get(d["file"])
        if not f:
            continue
        key = "text_writeup" if where == "writeup" and d.get("text_writeup") else "text"
        vals = {**S.values, "pages": f["pages"], "size": mb(f["bytes"])}
        cards.append((d["colour"], d["title"], sub(d.get(key) or "{pages} pages.", vals),
                      [(p + d["file"], d.get("link") or "Open (PDF)")], S.st("writeup/" + d["file"])))
    if where == "writeup" and S.man.get("sources") and S.url:
        cards.append(("ok", "For AI agents, and for checking", T("folder", "The structured proofs (every proof a tree of "
                      "small steps, each quoting the Lean lines it renders), the LaTeX source of every note and a guide for AI agents."),
                      [(f"{S.url}/tree/main/writeup", "Open the folder")], S.st("writeup")))
    if where == "home":
        cards.append(("arith", "Every edition", T("editions", "{editions} {editions_noun} since {first_edition_date}. Each handout "
                      "stays at its commit, with its SHA-256, so that a change can be traced."),
                      [(p + "#editions", "See the editions")], S.st("writeup/editions.json")))
    return cards


# ------------------------------------------------------------------------------------------------ the chapter tables
def _by_name(S: Site) -> dict:
    return {Path(c["file"]).name: c for c in (S.reading or {}).get("chapters") or []}


def chapter_table_home(S: Site) -> str:
    if not S.numbered:
        return ""
    by_light, rows = _by_name(S), []
    for n, c in enumerate(S.numbered, start=1):
        notes = [s for s in c.get("sections") or [] if s.get("note")]
        li = "".join(f'<li>{note_link(S, s)}</li>' for s in notes)
        det = (f'<details><summary>{len(notes)} note{"s" if len(notes) != 1 else ""}</summary><ul>{li}</ul></details>' if notes else "")
        page = f"writeup/browse/chapter-{n}.html"
        title = (f'<a href="{page}"><b>{esc(c["title"])}</b></a>' if S.has_browse(f"chapter-{n}.html") else f"<b>{esc(c['title'])}</b>")
        light = by_light.get(Path(c["file"]).name) if c.get("file") else None
        pages = (f'{c["pages"]}' + (f' <span class="dim">/ {light["pages"]}</span>' if light else "")) if c.get("pages") else "–"
        links = []
        if S.has_browse(f"chapter-{n}.html"):
            links.append(f'<a href="{page}">Browse</a>')
        if c.get("file"):
            links.append(f'<a href="writeup/{esc(c["file"])}">PDF</a>')
        if light:
            links.append(f'<a href="writeup/{esc(light["file"])}">Light PDF</a>')
        rows.append(f'<tr><td class="part">{esc(c["numeral"])}</td><td>{title}{det}</td><td class="num">{pages}</td>'
                    f'<td class="links">{" · ".join(links) or "–"}</td></tr>')
    heading = sub(S.cfg.get("chapters_heading") or "The book in {chapters} {chapters_noun}", S.values)
    return f"""
  <h2 id="chapters">{esc(heading)}</h2>
  <p class="stampline">{S.st("writeup/chapters", "writeup/browse")}</p>
  <div class="scroll"><table class="chap">
   <thead><tr><th>chapter</th><th>title and notes</th><th>pages (handout / reading edition)</th><th>read</th></tr></thead>
   <tbody>
{chr(10).join(rows)}
   </tbody>
  </table></div>"""


def note_link(S: Site, s: dict) -> str:
    name = f"note-{s['note']}.html"
    return f'<a href="writeup/browse/{esc(name)}">{esc(s["title"])}</a>' if S.has_browse(name) else esc(s["title"])


def chapter_table_writeup(S: Site) -> str:
    parts = [c for c in S.chapters if c.get("file")]
    if not parts:
        return ""
    by_name = _by_name(S)
    rows = []
    for p in parts:
        name = Path(p["file"]).name
        notes = " · ".join(esc(s["title"]) for s in p.get("sections") or [] if s["title"] != p["title"])
        title = esc(p["title"]) + (f'<span class="notes">{notes}</span>' if notes else "")
        light = by_name.get(name)
        cells = [f'<td class="part">{esc(p["part"])}</td>', f"<td>{title}</td>",
                 f'<td class="num">{p["first_page"]}–{p["last_page"]}</td>',
                 f'<td class="links"><a href="{esc(p["file"])}">PDF</a> <span class="dim">{mb(p["bytes"])}</span></td>']
        if by_name:
            cells.append(f'<td class="links"><a href="{esc(light["file"])}">PDF</a> <span class="dim">{mb(light["bytes"])}</span></td>'
                         if light else '<td class="dim">–</td>')
        rows.append("<tr>" + "".join(cells) + "</tr>")
    return f"""
  <h2 id="chapters">Chapter by chapter</h2>
  <p class="stampline">{S.st("writeup/chapters")}</p>
  <p class="what">The pages of the handout cut at its chapters; the pages keep the handout's numbers, and every link is
  kept: a link into another part opens that part at the right page{', and the reading edition is cut the same way' if by_name else ''}.</p>
  <div class="scroll"><table>
   <thead><tr><th>part</th><th>contents</th><th>handout pages</th><th>handout, with Lean links</th>{'<th>reading edition</th>' if by_name else ''}</tr></thead>
   <tbody>
{chr(10).join(rows)}
   </tbody>
  </table></div>"""


# --------------------------------------------------------------------------------------------------- sources, earlier
def local_copy(S: Site, out: Path, href: str) -> None:
    """A relative link of the configuration to something in the repository is copied into the site."""
    if re.match(r"[a-z][a-z0-9+.-]*:|//|#", href):
        return
    rel = href.split("#")[0].split("?")[0]
    src = S.repo / rel
    if not src.exists() and S.extra_root:
        src = S.extra_root / rel
    dst = out / rel
    if not rel or dst.exists() or ".." in Path(rel).parts:
        return
    if src.is_dir():
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns(".git", ".doctrees", ".buildinfo"))
    elif src.is_file():
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)


def sources_html(S: Site) -> str:
    items = []
    if S.url:
        items.append((f"{S.url}#readme", "The status dashboard", "What the write-up contains, with its counts and its links.",
                      S.stamper.stamp("README.md")))
        items.append((S.url, "The repository", "The files of this site and the write-up, and the scripts that generate the pages.",
                      S.stamper.stamp(prefix="latest change")))
        if S.man.get("sources"):
            items.append((f"{S.url}/tree/main/writeup", "The write-up on GitHub, for agents", "The structured proofs, the LaTeX "
                          "sources of every note and a guide.", S.st("writeup")))
    art = S.man.get("artifact")
    ac = S.cfg.get("artifact") or {}
    if art and art.get("repository"):
        ref = (f'{"edition " + esc(art["edition"]) + ", " if art.get("edition") else ""}<a href="{esc(art["repository"])}/commit/'
               f'{esc(art["commit"])}">commit <code>{esc(art["commit"][:7])}</code></a> (the commit that the notes were read from)')
        items.append((art["repository"], ac.get("title") or "The Lean artifact", ac.get("text") or "The Lean repository that the write-up reads.", ref))
    for s in S.cfg.get("sources") or []:
        stamp = s.get("stamp") or (S.stamper.stamp(*([s["path"]] if isinstance(s.get("path"), str) else s["path"])) if s.get("path") else "")
        items.append((s["href"], s["title"], s.get("text") or "", stamp))
    return "\n".join(f'<li><b><a href="{esc(h)}">{esc(t)}</a></b>' + (f" · {rich(d)}" if d else "")
                     + (f'<span class="stamp">{st}</span>' if st else "") + "</li>" for h, t, d, st in items)


def earlier_html(S: Site, out: Path) -> str:
    e = S.cfg.get("earlier")
    if not e or not e.get("items"):
        return ""
    lis = []
    for it in e["items"]:
        local_copy(S, out, it["href"])
        paths = it.get("path")
        paths = [paths] if isinstance(paths, str) else (paths or [])
        st = S.stamper.last_changed(*paths) if paths else (it.get("stamp") or "")
        lis.append(f'<li><b><a href="{esc(it["href"])}">{esc(it["title"])}</a></b> · {rich(it.get("text") or "")}'
                   + (f'<span class="stamp">{st}</span>' if st else "") + "</li>")
    return (f'  <section class="earlier">\n    <h2 id="earlier">{esc(e.get("title") or "Earlier materials")}</h2>\n'
            f'    <p>{rich(e.get("text") or "")}</p>\n    <ul class="list">\n' + "\n".join(lis) + "\n    </ul>\n  </section>\n")


def footer_html(S: Site) -> str:
    paras = [rich(p.strip()) for p in re.split(r"\n\s*\n", S.cfg.get("footer") or "") if p.strip()]
    if not paras and S.url:
        paras = [rich(f"Corrections are welcome as [issues]({S.url}/issues): cite the note and the Lean lines.")]
    lic = S.cfg.get("licence")
    if lic:
        text = esc(lic.get("text") or "Licence")
        paras.append(f'<a href="{esc(lic["href"])}">{text}</a>' if lic.get("href") else text)
    return "\n  ".join(f"<p>{p}</p>" for p in paras)


# ------------------------------------------------------------------------------------------------------ the hero
def screenshot_html(S: Site):
    shot = S.repo / "assets" / "screens"
    sj = jload(shot / "reading-mode.json")
    if not sj or not (shot / sj.get("file", "reading-mode.webp")).is_file():
        return "", None
    cfgs = S.cfg.get("screenshot") or {}
    alt = cfgs.get("alt") or "A note of the browsable proof in reading mode: its PDF pages on the left, the structured proof and the Lean text of the chosen statement on the right"
    page = f"writeup/browse/{esc(sj['page'])}"
    html = (f'<figure class="shot"><a href="{page}"><img src="assets/screens/{esc(sj["file"])}" width="{sj["width"]}" '
            f'height="{sj["height"]}" alt="{esc(alt)}"></a><figcaption>The browsable proof in reading mode: '
            f'{esc(sj.get("page_title") or sj["page"])}. Edition {sj["edition"]}, {short_date(sj["date"])}. '
            f'<a href="{page}">Open this page →</a></figcaption></figure>')
    return html, sj


def figure_html(S: Site):
    svg_path = S.repo / "assets" / "figures" / "hero.svg"
    facts = jload(S.repo / "assets" / "figures" / "hero.json", {}) or {}
    if not svg_path.is_file():
        return "", ""
    return figures.for_page(svg_path.read_text(encoding="utf-8")), facts.get("caption") or ""


def status_html(S: Site) -> str:
    c, detail = S.cfg.get("status"), S.cfg.get("status_detail")
    if c:
        head = esc(sub(c, S.values))
    else:
        head = (f"{S.values['notes']} {S.values['notes_noun']} on {S.values['units_with_note']} of "
                f"{S.values['units']} {S.values['units_noun']}")
    tail = esc(sub(detail, S.values)) if detail else f"Edition {S.cur['edition']}, {when(S.cur['date'])} UTC; a working draft."
    return f"<b>{head}</b><br><span>{tail}</span>"


def title_html(cfg: dict) -> str:
    t, em = cfg["title"], cfg.get("title_em")
    if em and em in t and "*" not in t:
        t = t.replace(em, f"*{em}*", 1)
    return rich(t, em=True)


def home_page(S: Site, out: Path, has_extra=None) -> str:
    cfg = S.cfg
    svg, caption = figure_html(S)
    shot, _ = screenshot_html(S)
    cards = "\n".join(card(*c) for c in doc_cards(S, "home"))
    buttons = []
    if S.browse:
        buttons.append('<a class="btn" href="writeup/browse/">Browse the proof</a>')
    if S.docs.get("handout.pdf"):
        buttons.append(f'<a class="btn{"" if not buttons else " ghost"}" href="writeup/handout.pdf">The handout (PDF)</a>')
    if S.reading:
        buttons.append(f'<a class="btn ghost" href="writeup/{esc(S.reading["file"])}">The reading edition (PDF)</a>')
    buttons.append(f'<a class="btn{"" if not buttons else " ghost"}" href="writeup/#editions">Every edition</a>')
    lead = cfg.get("lead") or ("A compiled Lean artifact, read back into mathematics by two agents: notes written from "
                               "structured proofs that a program has checked against the Lean source.")
    note = f'  <p class="note">{rich(cfg["note"])}</p>\n' if cfg.get("note") else ""
    desc = cfg.get("description") or plain(lead)
    return fill((ASSETS / "home.html").read_text(encoding="utf-8"), {
        "title_plain": esc(plain(cfg["title"])), "description": esc(desc, quote=True), "font_links": font_links(cfg),
        "css": css(cfg), "figure": svg, "solo": "" if shot else " solo", "kicker": esc(cfg["kicker"]),
        "title_html": title_html(cfg), "lead": rich(sub(lead, S.values)), "status": status_html(S),
        "buttons": "\n      ".join(buttons), "screenshot": shot, "note": note,
        "read_heading": esc(cfg.get("read_heading") or "Read the proof"), "read_stamp": S.st("writeup"),
        "cards": cards, "chapters": chapter_table_home(S), "sources_block": (f'  <h2 id="sources">Sources</h2>\n  <ul class="list">\n{src}\n  </ul>\n' if (src := sources_html(S)) else ""), "earlier": earlier_html(S, out),
        "built": S.stamper.built_from(), "figure_caption": esc(caption), "footer": footer_html(S)})


# --------------------------------------------------------------------------------------------- the write-up page
def edition_row(S: Site, e: dict, commit, current: bool) -> str:
    sha = e.get("handout_sha256")
    repo = S.pub
    if commit and repo:
        ref = f'<a href="https://github.com/{repo}/commit/{commit}"><code>{commit[:7]}</code></a>'
        get = (f'<a href="https://github.com/{repo}/blob/{commit}/writeup/handout.pdf">view</a> · '
               f'<a href="https://raw.githubusercontent.com/{repo}/{commit}/writeup/handout.pdf">PDF</a>'
               + (f' · <a href="https://github.com/{repo}/tree/{commit}/writeup/chapters">chapters</a>' if e.get("chapters") else ""))
    else:
        ref, get = '<span class="dim">this site</span>', ('<a href="handout.pdf">PDF</a>' if sha else "–")
    tag = ' <span class="tag">current</span>' if current else ""
    return (f'<tr><td class="part">{e["edition"]}{tag}</td><td class="date">{when(e["date"])}</td>'
            f'<td>{esc(e.get("description") or "")}</td><td>{ref}</td>'
            f'<td>{f"<code title={chr(34)}{sha}{chr(34)}>{sha[:16]}</code>" if sha else "–"}</td><td class="links">{get}</td></tr>')


def writeup_page(S: Site, out: Path) -> str:
    cfg, cur, eds = S.cfg, S.cur, S.eds
    built = S.stamper.sha_env if S.stamper.public else ""
    pin = cur.get("commit") or (built if re.fullmatch(r"[0-9a-f]{40}", built or "") else None)
    history = list(reversed(eds["editions"]))
    rows = [] if cur.get("commit") else [edition_row(S, cur, pin, True)]
    rows += [edition_row(S, e, e["commit"], e["edition"] == cur["edition"]) for e in history]
    sha = cur.get("handout_sha256")
    status = (f'<b>Edition {cur["edition"]}</b>, {when(cur["date"])} UTC<br><span>'
              + (f'Handout SHA-256 <code style="color:inherit">{sha[:16]}</code>…' if sha else "No handout in this edition")
              + (f' · commit <a href="https://github.com/{S.pub}/commit/{pin}" style="color:#a5b4fc"><code style="color:inherit">{pin[:7]}</code></a>'
                 if pin and S.pub else "") + "</span>")
    buttons = []
    if S.docs.get("handout.pdf"):
        buttons.append('<a class="btn" href="handout.pdf">The handout (PDF)</a>')
    if any(c.get("file") for c in S.chapters):
        buttons.append('<a class="btn ghost" href="#chapters">Chapter by chapter</a>')
    if S.reading:
        buttons.append(f'<a class="btn ghost" href="{esc(S.reading["file"])}">The reading edition</a>')
    if S.browse:
        buttons.append('<a class="btn ghost" href="browse/">The browsable proof</a>')
    buttons.append('<a class="btn ghost" href="#editions">Every edition</a>')
    lead = cfg.get("writeup_lead") or cfg.get("lead") or ""
    lead = sub(lead, S.values)
    desc = cfg.get("description") or plain(lead)
    what = f'<p class="what">What changed: {esc(cur["description"])}.</p>' if cur.get("description") else ""
    note = f'  <p class="note">{rich(cfg["note"])}</p>\n' if cfg.get("note") else ""
    first = S.first
    if S.pub:
        fine = (f"The list is derived from the git history of the publishing repository: an edition is a commit whose message "
                f"begins with “{esc(cfg.get('edition_prefix', 'feat(writeup): edition'))} N:”, and edition 1 is the commit that "
                "added the handout. Nothing in it is typed by hand.")
    else:
        fine = "The list is derived from the git history of the publishing repository. Nothing in it is typed by hand."
    home_title = plain(cfg.get("crumb") or cfg["title"])
    return fill((ASSETS / "writeup.html").read_text(encoding="utf-8"), {
        "title_plain": esc(cfg.get("writeup_title") or f"The write-up: every edition of {plain(cfg['title'])}"),
        "description": esc(desc, quote=True), "font_links": font_links(cfg), "css": css(cfg),
        "home_title": esc(home_title), "kicker": esc(cfg.get("writeup_kicker") or "The write-up · a working draft"),
        "title_html": esc(cfg.get("writeup_title") or "The write-up, read as mathematics"), "lead": rich(lead), "status": status,
        "buttons": "".join(buttons), "note": note, "edition": cur["edition"], "edition_day": day(cur["date"]),
        "current_stamp": S.st("writeup"), "what_changed": what,
        "cards": "\n".join(card(*c) for c in doc_cards(S, "writeup")), "chapters": chapter_table_writeup(S),
        "n_editions": len(rows), "first_day": day(first), "editions_stamp": S.st("writeup/editions.json"),
        "edition_rows": "\n".join(rows), "editions_fine": fine, "footer": footer_html(S)})


# ------------------------------------------------------------------------------------------------------ the build
def relative_links(page: Path, out: Path) -> list:
    text = re.sub(r"<script\b.*?</script>", "", page.read_text(encoding="utf-8"), flags=re.S)
    bad = []
    for target in set(re.findall(r'(?:href|src)="([^"#][^"]*)"', text)):
        if re.match(r"[a-z][a-z0-9+.-]*:|//", target):
            continue
        path = (page.parent / target.split("#")[0].split("?")[0]).resolve()
        if path.is_dir():
            path = path / "index.html"
        if not path.exists():
            bad.append(f"{page.relative_to(out)}: {target}")
    return sorted(bad)


def render(repo: Path, cfg: dict, out: Path, env=None, extra_root=None) -> dict:
    """Write the site into out (emptied first) and return {"files", "bytes", "broken"}."""
    repo, out = Path(repo), Path(out)
    S = Site(repo, cfg, env, extra_root)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    (out / ".nojekyll").write_text("", encoding="utf-8")
    shutil.copytree(S.wu, out / "writeup", ignore=shutil.ignore_patterns("notes", "structured-proofs", ".DS_Store"))
    shot = repo / "assets" / "screens"
    if (shot / "reading-mode.json").is_file():
        (out / "assets" / "screens").mkdir(parents=True)
        for f in shot.iterdir():
            if f.is_file():
                shutil.copy2(f, out / "assets" / "screens" / f.name)
    (out / "writeup" / "index.html").write_text(writeup_page(S, out), encoding="utf-8")
    for s in cfg.get("sources") or []:
        local_copy(S, out, s["href"])
    (out / "index.html").write_text(home_page(S, out), encoding="utf-8")
    if (out / "writeup" / "browse").is_dir():            # read by the pages of the browsable proof
        sha, _ = S.stamper.last_commit("writeup/browse")
        sha = sha if S.stamper.public else None
        jdump(out / "writeup" / "browse" / "stamp.json", {
            "edition": S.cur["edition"], "date": S.cur["date"][:10], "commit": sha,
            "commit_url": f"{S.url}/commit/{sha}" if sha and S.url else None, "editions_url": "../index.html#editions"})
    broken = relative_links(out / "index.html", out) + relative_links(out / "writeup" / "index.html", out)
    files = [p for p in out.rglob("*") if p.is_file()]
    return {"files": len(files), "bytes": sum(p.stat().st_size for p in files), "broken": broken}
