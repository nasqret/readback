"""The import: what a reader needs from a workspace, copied into <publishing repository>/writeup/ with a manifest.

    writeup/handout.pdf             the book of the workspace (book/handout/handout.pdf or book/book.pdf)
    writeup/<id>.pdf                every extra document of web.documents
    writeup/chapters/               the handout cut at its chapters (needs pypdf), links kept
    writeup/reading/                the reading edition (the light edition when the workspace has built it), cut too
    writeup/browse/                 the workspace's static site, copied whole
    writeup/notes/, structured-proofs/   sources of the notes and the structured proofs, for agents and for checking
    writeup/editions.json           every published edition, from the git history of the publishing clone
    writeup/MANIFEST.json           counts, chapters, and the SHA-256 of every file

Everything is built in a folder outside the repository and replaces writeup/ only when the whole import has passed:
a refusal (a private name, a lost link) leaves writeup/ as it was. The private patterns (web.private.scrub: rewrites and
a forbidden pattern; web.private.leak_patterns: one regular expression per line) are applied to every text file and to
the text and metadata of every PDF.
"""
from __future__ import annotations

import gzip
import json
import re
import shutil
import sys
import tempfile
import urllib.parse
from pathlib import Path

import book_outline

from . import editions, pdfsplit
from .util import have, jdump, jload, now_utc, pdf_facts, run, sha256

KEEP = {"README.md", "AGENTS.md"}
SCHEMA = "readback/web-manifest/1"


class ImportRefused(Exception):
    pass


class Guard:
    """The scrub and the leak scan of the import."""

    def __init__(self, private: dict | None = None, scrub_file=None, leak_file=None):
        private = private or {}
        scrub_file = scrub_file or private.get("scrub")
        leak_file = leak_file or private.get("leak_patterns")
        self.scrub = []
        self.forbidden = None
        if scrub_file:
            data = jload(Path(scrub_file).expanduser())
            if not isinstance(data, dict):
                raise ImportRefused(f"{scrub_file} is not a JSON file with 'scrub' and 'forbidden'")
            self.scrub = [(re.compile(a), b) for a, b in data.get("scrub", [])]
            self.forbidden = re.compile(data["forbidden"]) if data.get("forbidden") else None
        self.leaks = []
        if leak_file:
            for line in Path(leak_file).expanduser().read_text(encoding="utf-8").splitlines():
                if line.strip() and not line.startswith("#"):
                    self.leaks.append(re.compile(line.strip(), re.I))
        self.allow = [str(x) for x in private.get("allow", [])]
        self.active = bool(self.scrub or self.forbidden or self.leaks)
        self.pdf_unscanned = 0

    def scrub_text(self, s: str) -> str:
        for pat, rep in self.scrub:
            s = pat.sub(rep, s)
        for _, rep in self.scrub:
            s = s.replace(f"${rep}$", rep)
        return s

    def leak(self, s: str):
        if self.forbidden:
            m = self.forbidden.search(s)
            if m:
                return m.group(0)
        for pat in self.leaks:
            m = pat.search(s)
            if m:
                return m.group(0)
        return None

    def check_text(self, s: str, where) -> None:
        for a in self.allow:
            s = s.replace(a, "")
        hit = self.leak(s)
        if hit:
            raise ImportRefused(f"{where} contains a private name or path ({hit!r}); not imported")

    def check_pdf(self, path: Path, where) -> None:
        with open(path, "rb") as fh:
            if fh.read(5) != b"%PDF-":
                raise ImportRefused(f"{where} is not a PDF; not imported")
        if not self.active:
            return
        if not (have("pdfinfo") and have("pdftotext")):
            self.pdf_unscanned += 1
            return
        info = run(["pdfinfo", str(path)]).stdout
        text = run(["pdftotext", str(path), "-"]).stdout
        self.check_text(info + text, where)

    def copy_text(self, src: Path, dst: Path) -> None:
        s = self.scrub_text(src.read_text(encoding="utf-8"))
        self.check_text(s, src)
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(s, encoding="utf-8")

    def copy_pdf(self, src: Path, dst: Path) -> None:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        self.check_pdf(dst, src)


def printable(data: bytes) -> str:
    return "\n".join(m.decode("ascii") for m in re.findall(rb"[\x20-\x7e]{4,}", data))


def roman(s: str):
    values = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
    if not s or any(c not in values for c in s):
        return None
    total = sum(-values[a] if values[a] < values[b] else values[a] for a, b in zip(s, s[1:])) + values[s[-1]]
    return total if total > 0 else None


def _log(msg: str) -> None:
    print(msg, file=sys.stderr)


# ------------------------------------------------------------------------------------------------ the pieces
def first_existing(ws: Path, *rels: str):
    for rel in rels:
        if (ws / rel).is_file():
            return ws / rel
    return None


def note_list(ws: Path) -> list:
    out = []
    for spec in sorted((ws / "notes").glob("*/spec.json")):
        s = jload(spec, {}) or {}
        out.append({"slug": spec.parent.name, "unit": str(s.get("unit")), "title": s.get("title") or spec.parent.name})
    return out


def chapters_for(ws: Path, outline: dict, notes: list, cut) -> list:
    """The parts of the handout: front matter, the chapters, the back matter. From the cut PDFs when there are any,
    otherwise from the book outline of the workspace, without PDFs."""
    title_of = {n["slug"]: n["title"] for n in notes}
    by_numeral = {c["numeral"]: c for c in outline["chapters"]}

    def sections(c):
        return [{"title": title_of.get(s, s), "note": s} for s in c["notes"]]
    parts = []
    if cut:
        for p in cut:
            c = by_numeral.get(p.get("numeral", ""))
            parts.append({**p, "file": f"chapters/{p['file']}", **({"sections": sections(c)} if c else {})})
        return parts
    for c in outline["chapters"]:
        if c["notes"]:
            parts.append({"part": f"Chapter {c['numeral']}", "numeral": c["numeral"], "title": c["title"],
                          "sections": sections(c)})
    return parts


def import_reading(ws: Path, out: Path, guard: Guard, url: str):
    src = ws / "book" / "reading"
    light = src / "light" / "reading-handout-light.pdf"
    pdf = light if light.is_file() else src / "reading-handout.pdf"
    if not pdf.is_file():
        _log("reading edition: not built in the workspace (book/reading/reading-handout.pdf); not imported")
        return None
    dst = out / "reading"
    guard.copy_pdf(pdf, dst / "reading-handout.pdf")
    info = {"file": "reading/reading-handout.pdf", "light": pdf == light, **pdf_facts(dst / "reading-handout.pdf")}
    info["chapters"] = []
    cut = None
    if pdfsplit.available():
        try:
            cut = pdfsplit.split_pdf(dst / "reading-handout.pdf", dst / "chapters", f"{url}/writeup/reading/chapters/",
                                     strict=False)
        except pdfsplit.SplitError as exc:
            raise ImportRefused(f"reading edition: {exc}")
        except Exception as exc:
            _log(f"reading edition: could not be cut ({type(exc).__name__}: {str(exc)[:80]}); the workspace's chapter PDFs are used")
    if cut is not None:
        info["chapters"] = [{**p, "file": f"reading/chapters/{p['file']}"} for p in cut[0]]
        info["chapter_links"] = cut[1]
    else:                                  # the chapter PDFs that the workspace made, if any: I.pdf, II.pdf, ...
        folder = (src / "light" / "chapters") if light.is_file() else (src / "chapters")
        for f in sorted(folder.glob("*.pdf"), key=lambda f: (f.stem != "front-matter", f.stem == "back-matter",
                                                              roman(f.stem) or 0, f.stem)):
            name = f"chapter-{roman(f.stem)}.pdf" if roman(f.stem) else f.name
            guard.copy_pdf(f, dst / "chapters" / name)
            info["chapters"].append({"file": f"reading/chapters/{name}", "part": f.stem if not roman(f.stem) else f"Chapter {f.stem}",
                                     "numeral": f.stem if roman(f.stem) else None, "title": f.stem,
                                     **{k: v for k, v in pdf_facts(dst / "chapters" / name).items() if k != "sha256"}})
    return info


def import_browse(site: Path, out: Path, guard: Guard, max_mib: int):
    if not (site / "index.html").is_file():
        _log(f"browse: no static site at {site} (index.html missing; run `rb.py site`); not imported")
        return None
    root = site.resolve()
    files = [p for p in sorted(site.rglob("*")) if (p.is_file() or p.is_symlink())
             and not any(x.startswith(".") or x == "__pycache__" for x in p.relative_to(site).parts)]
    for p in files:
        if p.is_symlink() and (root not in p.resolve().parents or not p.resolve().is_file()):
            raise ImportRefused(f"{p} is a link that leaves the site or leads nowhere; not imported")
    size = sum(p.stat().st_size for p in files)
    if size > max_mib * 2 ** 20:
        _log(f"browse: the site has {size / 2**20:.1f} MiB, more than {max_mib} MiB (web.browse_max_mib); not imported")
        return None
    dst = out / "browse"
    for p in files:
        rel = p.relative_to(site)
        guard.check_text(rel.as_posix(), f"the file name {rel}")
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        data = p.read_bytes()
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            text = None
        if text is not None:
            if "vendor" in rel.parts:           # third-party code is copied as it is, and scanned
                guard.check_text(text, p)
            else:
                text = guard.scrub_text(text)
                guard.check_text(text, p)
                data = text.encode("utf-8")
            target.write_bytes(data)
        elif p.suffix.lower() == ".pdf":
            target.write_bytes(data)
            guard.check_pdf(target, p)
        else:
            if p.suffix.lower() == ".gz":
                inner = gzip.decompress(data).decode("utf-8", "replace")
                if guard.scrub_text(inner) != inner:
                    raise ImportRefused(f"{p} names what the scrub rewrites; compressed files are not rewritten")
                guard.check_text(inner, p)
            if guard.active:
                guard.check_text(printable(data), p)
            target.write_bytes(data)
    broken, pages = [], sorted(dst.rglob("*.html"))
    for page in pages:
        text = re.sub(r"<script\b.*?</script>", "", page.read_text(encoding="utf-8"), flags=re.S)
        for target in sorted(set(re.findall(r'(?:href|src)="([^"#][^"]*)"', text))):
            if re.match(r"[a-zA-Z][a-zA-Z0-9+.-]*:|//", target):
                continue
            path = Path(urllib.parse.unquote(target.split("#")[0].split("?")[0]))
            path = (page.parent / path).resolve() if not path.is_absolute() else path
            if path.is_dir():
                path = path / "index.html"
            if not path.exists() or out.resolve() not in path.parents:
                broken.append(f"{page.relative_to(dst)}: {target}")
    if broken:
        _log(f"WARNING: browse: {len(broken)} links do not resolve inside writeup/, e.g. " + "; ".join(broken[:5]))
    copied = sorted(p for p in dst.rglob("*") if p.is_file())
    return {"index": "browse/index.html", "files": len(copied), "pages": len(pages),
            "bytes": sum(p.stat().st_size for p in copied), "unresolved_links": len(broken)}


def import_sources(ws: Path, out: Path, guard: Guard) -> dict:
    """The sources of the notes and the structured proofs, as text, for agents and for checking."""
    n_notes = n_units = 0
    for spec in sorted((ws / "notes").glob("*/spec.json")):
        N = spec.parent
        for f in (f"{N.name}.tex", "data.tex", "spec.json", "concordance.json", "reader.json"):
            if (N / f).is_file():
                guard.copy_text(N / f, out / "notes" / N.name / f)
        if (N / f"{N.name}.tex").is_file():
            n_notes += 1
    for U in sorted((ws / "reading" / "units").glob("*")) if (ws / "reading" / "units").is_dir() else []:
        if not U.is_dir() or not (U / "unit.json").is_file():
            continue
        for f in ("unit.json", "README.md", "CORRECTIONS.md"):
            if (U / f).is_file():
                guard.copy_text(U / f, out / "structured-proofs" / U.name / f)
        for p in sorted((U / "proofs").glob("*.json")):
            guard.copy_text(p, out / "structured-proofs" / U.name / "proofs" / p.name)
        n_units += 1
    return {"notes_with_source": n_notes, "units_with_structured_proofs": n_units}


def compute_facts(ws: Path, spec: dict) -> dict:
    """web.facts: {"name": {"glob": "...", "sum_len_of": "key"}} -> numbers computed from workspace files."""
    out = {}
    for name, how in spec.items():
        total = 0
        for p in sorted(ws.glob(how["glob"])):
            data = jload(p, [])
            items = data if isinstance(data, list) else data.get("entries", [])
            key = how.get("sum_len_of")
            total += sum(len(e.get(key) or []) for e in items) if key else len(items)
        out[name] = total
    return out


def readme_text(man: dict) -> str:
    cur = man["edition_number"]
    return (f"# The write-up, edition {cur}\n\nThis folder is imported from a Readback workspace by `web import`. It holds "
            "the handout, the reading edition, the browsable proof, the sources of the notes and the structured proofs, "
            "`editions.json` (every published edition) and `MANIFEST.json` (counts and the SHA-256 of every file). Check a "
            "file with `shasum -a 256`.\n")


# ------------------------------------------------------------------------------------------------ the whole import
def import_workspace(ws: Path, repo: Path, cfg: dict, clone=None, edition=None, site_dir=None, guard: Guard | None = None,
                     no_reading=False, no_browse=False, no_sources=False) -> dict:
    """Import into repo/writeup/ and return the manifest."""
    ws, repo = Path(ws), Path(repo)
    guard = guard or Guard(cfg.get("private"))
    final = repo / "writeup"
    out = Path(tempfile.mkdtemp(prefix="writeup-import-"))
    site_url = cfg.get("site_url") or ""
    try:
        for name in sorted(KEEP):
            if (final / name).is_file():
                shutil.copy2(final / name, out / name)
        previous = jload(final / "editions.json")
        rbj = jload(ws / "readback.json", {}) or {}
        art = rbj.get("artifact") or {}
        outline = book_outline.outline(ws)
        notes = note_list(ws)

        handout = first_existing(ws, "book/handout/handout.pdf", "book/book.pdf")
        documents, cut = {}, None
        if handout:
            guard.copy_pdf(handout, out / "handout.pdf")
            documents["handout.pdf"] = pdf_facts(out / "handout.pdf")
            if pdfsplit.available():
                try:
                    cut = pdfsplit.split_pdf(out / "handout.pdf", out / "chapters", f"{site_url}/writeup/chapters/")
                except pdfsplit.SplitError as exc:
                    raise ImportRefused(f"handout: {exc}")
                except Exception as exc:          # a PDF that pypdf cannot read: no chapter PDFs, the handout is still shown
                    _log(f"chapters: the handout could not be cut ({type(exc).__name__}: {str(exc)[:80]}); no chapter PDFs")
            else:
                _log("chapters: pypdf or poppler is missing; the handout is not cut into chapter PDFs")
        else:
            _log("handout: none (book/handout/handout.pdf or book/book.pdf); the site shows no handout")
        for d in cfg["documents"]:
            src = ws / d["src"]
            if src.is_file():
                guard.copy_pdf(src, out / d["file"])
                documents[d["file"]] = pdf_facts(out / d["file"])
            else:
                _log(f"document {d['id']}: {d['src']} does not exist; left out")
        chapters = chapters_for(ws, outline, notes, cut[0] if cut else None)

        reading = None if no_reading else import_reading(ws, out, guard, site_url)
        site = Path(site_dir) if site_dir else ws / "site"
        browse = None if no_browse else import_browse(site, out, guard, int(cfg.get("browse_max_mib", 100)))
        sources = {} if no_sources else import_sources(ws, out, guard)

        record = editions.record(out / "handout.pdf" if handout else None, cfg.get("publishing_repository"),
                                 Path(clone) if clone else None, previous, edition, cfg.get("edition_prefix", "feat(writeup): edition"))
        jdump(out / "editions.json", record)
        units = []
        for u in (jload(ws / "reading/ledger/units.json", {}) or jload(ws / "reading/units.proposal.json", {}) or {}).get("units", []):
            units.append({"unit": str(u["id"]), "title": u.get("title"), "members": len(u.get("members") or [])})
        artifact = None
        m = re.match(r"(https://github\.com/[^/]+/[^/]+)/", str(art.get("url") or ""))
        repo_url = (cfg.get("artifact") or {}).get("repository") or (m.group(1) if m else None)
        if art.get("commit"):
            artifact = {"repository": repo_url, "edition": (cfg.get("artifact") or {}).get("edition"),
                        "commit": art["commit"], "root_module": art.get("root_module")}
        files = sorted(p for p in out.rglob("*") if p.is_file() and p.name != "MANIFEST.json")
        man = {"schema": SCHEMA, "made": now_utc(), "name": rbj.get("name"), "edition_number": record["current"]["edition"],
               "artifact": artifact, "notes": notes, "units": units, "documents": documents, "chapters": chapters,
               "chapter_links": cut[1] if cut else None, "reading": reading, "browse": browse, "sources": sources,
               "facts": compute_facts(ws, cfg.get("facts") or {}), "outline_source": outline["source"],
               "files": {str(p.relative_to(out)): sha256(p) for p in files}}
        jdump(out / "MANIFEST.json", man)
        if not (out / "README.md").exists():
            (out / "README.md").write_text(readme_text(man), encoding="utf-8")
        final.mkdir(parents=True, exist_ok=True)
        for p in final.iterdir():
            shutil.rmtree(p) if p.is_dir() else p.unlink()
        for p in out.iterdir():
            shutil.move(str(p), str(final / p.name))
        if guard.pdf_unscanned:
            _log(f"WARNING: {guard.pdf_unscanned} PDFs were not scanned for private names (pdfinfo and pdftotext are missing)")
        return man
    finally:
        shutil.rmtree(out, ignore_errors=True)
