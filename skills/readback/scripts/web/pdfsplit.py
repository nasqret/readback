"""Cut a PDF at the top level of its outline into the front matter, one PDF per chapter and the back matter, keeping
every link: a link to a page of the same part stays, a link into another part becomes a link to that page of that
part on the site. Needs pypdf (python3 -m pip install pypdf); without it `available()` is False and the import
leaves the chapter PDFs out (the site then lists the chapters without them).

The outline's chapters are entries titled "I. Title" (a Roman numeral, a full stop, a title). Ported from the
publishing script of the first large project, which also counted the links of every page against the handout's
(pdfinfo -url) and refused to continue when one was lost.
"""
from __future__ import annotations

import bisect
import collections
import re
import shutil
import subprocess
from pathlib import Path

try:
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import (ArrayObject, ByteStringObject, DictionaryObject, IndirectObject, NameObject,
                               NumberObject, TextStringObject)
except ImportError:                       # optional
    PdfReader = None


class SplitError(Exception):
    pass


def available() -> bool:
    return PdfReader is not None and shutil.which("pdfinfo") is not None and shutil.which("pdftotext") is not None


ROMAN = re.compile(r"(?P<numeral>[IVXLCDM]+)\.\s+(?P<title>\S.*)")      # a chapter of the outline: "V. Theorem A: ..."
NUMBERED = re.compile(r"^\d+(?:\.\d+)*\s+")                              # "0.8 The seesaw identity" -> its title


def urls_by_page(pdf: Path) -> dict[int, list[str]]:
    """The targets of the external links of a PDF, by page (counted from 1), as pdfinfo -url lists them."""
    out = collections.defaultdict(list)
    listing = subprocess.run(["pdfinfo", "-url", str(pdf)], capture_output=True, text=True, check=True).stdout
    for line in listing.splitlines()[1:]:
        fields = line.split(None, 2)
        if len(fields) == 3 and fields[0].isdigit():
            out[int(fields[0])].append(fields[2].strip())
    return out


# ---------------------------------------------------------------------------------------------- the chapter PDFs
def outline_top(reader: PdfReader) -> list[tuple[str, int | None, list[tuple[str, int | None]]]]:
    """The top level of the outline: (title, page index, [(title, page index) of its children])."""
    def page(item):
        try:
            return reader.get_destination_page_number(item)
        except Exception:      # an entry whose destination does not resolve has no page
            return None
    top = []
    for item in reader.outline:
        if isinstance(item, list):
            if top:
                top[-1][2].extend((c.title, page(c)) for c in item if not isinstance(c, list))
            continue
        top.append((item.title, page(item), []))
    return top


def annotations(page) -> list:
    annots = page.get("/Annots")
    return [a.get_object() for a in annots.get_object()] if annots is not None else []


def link_target(reader: PdfReader, annot, pages_by_id: dict, named: dict) -> tuple[bool, int | None]:
    """(is it a link inside the document, the page index it leads to or None)."""
    if annot.get("/Subtype") != "/Link":
        return False, None
    action = annot.get("/A")
    if action is not None:
        action = action.get_object()
        if action.get("/S") != "/GoTo":
            return False, None
        dest = action.get("/D")
    else:
        dest = annot.get("/Dest")
    if dest is None:
        return False, None
    dest = dest.get_object() if isinstance(dest, IndirectObject) else dest
    if isinstance(dest, ArrayObject):
        ref = dest[0] if len(dest) else None
        return True, pages_by_id.get(ref.idnum) if isinstance(ref, IndirectObject) else None
    name = dest.decode("latin-1") if isinstance(dest, ByteStringObject) else str(dest)
    target = named.get(name)
    return True, (reader.get_destination_page_number(target) if target is not None else None)


def label_tree(labels: list[str]) -> DictionaryObject:
    """/PageLabels for pages labelled as in the source (runs of decimal labels; any other label as a prefix)."""
    nums, prev = ArrayObject(), None
    for i, label in enumerate(labels):
        decimal = label.isdigit() and int(label) >= 1
        if decimal and prev is not None and prev.isdigit() and int(label) == int(prev) + 1:
            prev = label
            continue
        style = ({NameObject("/S"): NameObject("/D"), NameObject("/St"): NumberObject(int(label))} if decimal
                 else {NameObject("/P"): TextStringObject(label)})
        nums += [NumberObject(i), DictionaryObject(style)]
        prev = label
    return DictionaryObject({NameObject("/Nums"): nums})


def contents_page(pdf: Path, last: int) -> int | None:
    """The page index of the table of contents among the pages 0..last, found by its heading."""
    text = subprocess.run(["pdftotext", "-f", "1", "-l", str(last + 1), str(pdf), "-"],
                          capture_output=True, text=True, check=True).stdout
    for i, page in enumerate(text.split("\f")):
        lines = [line.strip() for line in page.splitlines() if line.strip()]
        if lines and lines[0] == "Contents":
            return i
    return None


def split_pdf(src: Path, dest: Path, url: str, strict: bool = True, check=None) -> tuple[list[dict], dict] | None:
    """Cut a PDF at the top level of its outline: the front matter (the pages before the first chapter, an entry
    "I. Title"), one PDF per chapter, and the back matter (from the first entry after the last chapter). The parts
    are written to dest as front-matter.pdf, chapter-<k>.pdf, back-matter.pdf; `url` is their folder on the site.
    Kept in every part: its outline, its named destinations, the page labels of the source, the language. Returns
    (the parts, counts of the links), or None if the outline has no chapter. A link of the source that leads nowhere
    stops the import if `strict`, and is otherwise left out of the parts and counted."""
    reader = PdfReader(src)
    n = len(reader.pages)
    top = outline_top(reader)
    chapters = [(k, entry) for k, entry in enumerate(top) if ROMAN.fullmatch(entry[0]) and entry[1] is not None]
    if not chapters:
        return None
    labels = reader.page_labels
    named = reader.named_destinations
    note_at = {}                         # the first page of each note of the handout: its destination note:<slug>.1
    for name, d in named.items():
        m = re.fullmatch(r"note:(.+)\.1", name)
        if m:
            note_at[reader.get_destination_page_number(d)] = m.group(1)

    first = chapters[0][1][1]
    after = [entry for entry in top[chapters[-1][0] + 1:] if entry[1] is not None]
    back = after[0][1] if after else n
    parts = []
    if first > 0:
        heads = [(p, t) for t, p, _ in top[:chapters[0][0]] if p is not None and p < first]
        c = contents_page(src, first - 1)
        if c is not None:
            heads.append((c, "Contents"))
        if not any(p == 0 for p, _ in heads):
            heads.append((0, "Title page"))
        parts.append({"file": "front-matter.pdf", "part": "Front matter",
                      "title": " · ".join(t for _, t in sorted(heads, key=lambda h: h[0])),
                      "start": 0, "end": first - 1, "sections": []})
    for j, (_, (title, p, kids)) in enumerate(chapters):
        end = (chapters[j + 1][1][1] if j + 1 < len(chapters) else back) - 1
        m = ROMAN.fullmatch(title)
        sections = [{"title": NUMBERED.sub("", t, count=1), "page": labels[q], **({"note": note_at[q]} if q in note_at else {})}
                    for t, q in kids if q is not None]
        parts.append({"file": f"chapter-{j + 1}.pdf", "part": f"Chapter {m['numeral']}", "numeral": m["numeral"],
                      "title": m["title"], "start": p, "end": end, "sections": sections})
    if back < n:
        parts.append({"file": "back-matter.pdf", "part": "Back matter", "title": " · ".join(t for t, _, _ in after),
                      "start": back, "end": n - 1, "sections": []})
    if [p["start"] for p in parts] != sorted({p["start"] for p in parts}) or any(p["end"] < p["start"] for p in parts):
        raise SplitError(f"the outline of {src.name} does not cut it into consecutive parts")

    # A link into another part leads to that page of that part on the site (the reader's objects are changed in
    # memory before any part is written, so every part sees the change).
    starts = [p["start"] for p in parts]
    part_of = lambda i: bisect.bisect_right(starts, i) - 1                # noqa: E731
    pages_by_id = {pg.indirect_reference.idnum: i for i, pg in enumerate(reader.pages)}
    moved = collections.defaultdict(list)        # page index -> the new targets of its links into other parts
    internal = dangling = 0
    for i, page in enumerate(reader.pages):
        for annot in annotations(page):
            inside, target = link_target(reader, annot, pages_by_id, named)
            if not inside:
                continue
            if target is None:
                if strict:
                    raise SplitError(f"a link on page {i + 1} of {src.name} leads nowhere")
                dangling += 1                    # the parts leave it out (pypdf drops a link to nowhere)
                continue
            internal += 1
            q = part_of(target)
            if q == part_of(i):
                continue
            to = f"{url}{parts[q]['file']}#page={target - parts[q]['start'] + 1}"
            annot[NameObject("/A")] = DictionaryObject({NameObject("/S"): NameObject("/URI"),
                                                        NameObject("/URI"): TextStringObject(to)})
            if "/Dest" in annot:
                del annot["/Dest"]
            moved[i].append(to)

    dest.mkdir(parents=True, exist_ok=True)
    doc = str((reader.metadata or {}).get("/Title") or src.stem)
    lang = reader.root_object.get("/Lang")
    for p in parts:
        w = PdfWriter()
        w.append(reader, pages=(p["start"], p["end"] + 1), import_outline=True)
        name = f"Chapter {p['numeral']}. {p['title']}" if "numeral" in p else (
            p["part"] if p["file"] == "front-matter.pdf" else p["title"])
        w.add_metadata({"/Title": f"{name} — {doc}",
                        "/Subject": f"Pages {labels[p['start']]}–{labels[p['end']]} of {doc}"})
        w.root_object[NameObject("/PageLabels")] = label_tree(labels[p["start"]:p["end"] + 1])
        if lang is not None:
            w.root_object[NameObject("/Lang")] = TextStringObject(str(lang))
        if len(w.outline):
            w.page_mode = "/UseOutlines"
        with open(dest / p["file"], "wb") as fh:
            w.write(fh)

    # The check: every external link of every page is in its part, and every link inside a part resolves there.
    want = urls_by_page(src)
    kept = 0
    for k, p in enumerate(parts):
        f = dest / p["file"]
        have = urls_by_page(f)
        for local in range(1, p["end"] - p["start"] + 2):
            i = p["start"] + local - 1
            if collections.Counter(have.get(local, [])) != collections.Counter(want.get(i + 1, []) + moved.get(i, [])):
                raise SplitError(f"the links of page {i + 1} of {src.name} did not survive in {f.name}")
        part = PdfReader(f)
        if len(part.pages) != p["end"] - p["start"] + 1:
            raise SplitError(f"{f.name} has {len(part.pages)} pages, not {p['end'] - p['start'] + 1}")
        ids = {pg.indirect_reference.idnum: i for i, pg in enumerate(part.pages)}
        dests = part.named_destinations
        for i, page in enumerate(part.pages):
            for annot in annotations(page):
                inside, target = link_target(part, annot, ids, dests)
                if inside and target is None:
                    raise SplitError(f"a link on page {i + 1} of {f.name} leads nowhere")
                kept += inside
        if check:
            check(f)
        p.update({"first_page": labels[p["start"]], "last_page": labels[p["end"]], "pages": len(part.pages),
                  "bytes": f.stat().st_size, "links": sum(len(v) for v in have.values()),
                  "links_to_other_parts": sum(len(moved.get(i, [])) for i in range(p["start"], p["end"] + 1))})
    n_moved = sum(len(v) for v in moved.values())
    if kept != internal - n_moved:
        raise SplitError(f"{internal - n_moved - kept} internal links of {src.name} were lost in the parts")
    counts = {"external": sum(len(v) for v in want.values()), "internal": internal, "to_other_parts": n_moved,
              **({"leading_nowhere": dangling} if dangling else {})}
    for p in parts:
        del p["start"], p["end"]
    return parts, counts


