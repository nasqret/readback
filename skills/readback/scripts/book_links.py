"""Checks of an assembled book (needs pypdf, which is optional for the rest of the skill).

check_note_links(book_pdf, {slug: note_pdf}): every clickable rectangle and every destination of every note PDF,
after its inclusion in the book (pdfpages places each page as a form; newpax restores the links), is where the
transformed original would put it: within 0.5 pt, link by link, and no link is added. Counts the links.

check_page_labels(book_pdf): the page labels of the book equal the printed (global) page numbers, and the number that
is printed on each page (found by pdftotext) is the page's.

    python3 book_links.py BOOK.pdf NOTE.pdf ...      # the first check; note folders give the slugs
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from itertools import product
import json
from numbers import Real
import re
import subprocess
from pathlib import Path

from pypdf import PdfReader, Transformation


def placement(page, source_box):
    """Read the transform at which pdfpages draws the source page's Form XObject."""
    matrix = Transformation()
    stack, placements = [], []
    objects = page["/Resources"].get("/XObject", {})
    for args, op in page.get_contents().operations:
        if op == b"q":
            stack.append(matrix)
        elif op == b"Q":
            matrix = stack.pop()
        elif op == b"cm":
            matrix = Transformation(tuple(map(float, args))).transform(matrix)
        elif op == b"Do":
            form = objects[args[0]]
            if form.get("/Subtype") == "/Form" and all(abs(a - b) < 0.1 for a, b in zip(form["/BBox"], source_box)):
                local = Transformation(tuple(map(float, form.get("/Matrix", (1, 0, 0, 1, 0, 0)))))
                placements.append(local.transform(matrix))
    if len(placements) != 1:
        raise ValueError(f"Expected one included page form, found {len(placements)}")
    return placements[0]


def box(rect, matrix):
    corners = [matrix.apply_on((float(x), float(y))) for x, y in product(rect[::2], rect[1::2])]
    xs, ys = zip(*corners)
    return (min(xs), min(ys), max(xs), max(ys))


def links(page, reader, names, page_map):
    for ref in page.get("/Annots", []):
        item = ref.get_object()
        if item.get("/Subtype") != "/Link":
            continue
        action = item.get("/A", {})
        if action.get("/S") == "/URI":
            yield ("URI", str(action["/URI"])), item["/Rect"], None
            continue
        dest = action.get("/D") if action.get("/S") == "/GoTo" else item.get("/Dest")
        if isinstance(dest, str):
            dest = names[dest].dest_array
        if not dest:
            raise ValueError(f"Unrecognized link action {action}")
        number = reader.get_page_number(dest[0].get_object())
        if number is None or number < 0:
            raise ValueError(f"Unresolved link destination {dest}")
        mode = str(dest[1])
        point = None
        zoom = None
        if mode == "/XYZ":
            if all(isinstance(c, Real) for c in dest[2:4]):
                point = tuple(map(float, dest[2:4]))
            if isinstance(dest[4], Real):
                zoom = float(dest[4])
        yield ("GoTo", page_map[number], mode, zoom), item["/Rect"], point


def check_note_links(handout, notes):
    book = PdfReader(handout)
    names = book.named_destinations
    counted = Counter()
    worst_rect = worst_point = 0.0
    occupied = set()
    for slug, pdf in notes.items():
        note = PdfReader(pdf)
        local_names = note.named_destinations
        pages = [book.get_destination_page_number(names[f"note:{slug}.{i + 1}"]) for i in range(len(note.pages))]
        if None in pages or set(pages) & occupied or len(set(pages)) != len(pages):
            raise ValueError(f"Unresolved or duplicated included page in {slug}")
        occupied.update(pages)
        matrices = {number: placement(book.pages[number], page.cropbox) for page, number in zip(note.pages, pages)}
        for source, number in zip(note.pages, pages):
            target = book.pages[number]
            expected = list(links(source, note, local_names, pages))
            remaining = defaultdict(list)
            for dest, rect, point in links(target, book, names, range(len(book.pages))):
                remaining[dest].append((tuple(map(float, rect)), point))
            for dest, rect, point in expected:
                area = box(rect, matrices[number])
                candidates = remaining[dest]
                if not candidates:
                    raise ValueError(f"Page {number + 1} of the handout is missing {dest} in {slug}")
                errors = [max(abs(a - b) for a, b in zip(area, actual)) for actual, _ in candidates]
                closest = min(range(len(errors)), key=errors.__getitem__)
                if errors[closest] > 0.5:
                    raise ValueError(f"Page {number + 1} of {slug}: link to {dest} displaced {errors[closest]:.2f} pt")
                _, target_point = candidates.pop(closest)
                if (point is None) != (target_point is None):
                    raise ValueError(f"Page {number + 1} of {slug}: changed destination coordinates for {dest}")
                if point is not None:
                    wanted = matrices[dest[1]].apply_on(point)
                    error = max(abs(a - b) for a, b in zip(wanted, target_point))
                    if error > 0.5:
                        raise ValueError(f"Page {number + 1} of {slug}: destination {dest} displaced {error:.2f} pt")
                    worst_point = max(worst_point, error)
                worst_rect = max(worst_rect, errors[closest])
                counted[dest[0]] += 1
            if any(remaining.values()):
                raise ValueError(f"Unexpected link on handout page {number + 1} in {slug}")
    return {"notes": len(notes), "included_pages": len(occupied), "handout_pages": len(book.pages),
            "external_links": counted["URI"], "internal_links": counted["GoTo"],
            "max_rectangle_error_pt": round(worst_rect, 4), "max_destination_error_pt": round(worst_point, 4)}


def last_word_at_foot(book: Path, page: int, size: tuple[float, float]) -> str:
    """The last word, in the order of the content stream, of the strip at the bottom centre of a page."""
    w, h = size
    r = subprocess.run(["pdftotext", "-q", "-raw", "-f", str(page), "-l", str(page), "-r", "72", "-x", str(int(w * 0.30)),
                        "-y", str(int(h * 0.90)), "-W", str(int(w * 0.40)), "-H", str(int(h * 0.10)), str(book), "-"],
                       capture_output=True, text=True)
    words = r.stdout.split()
    return words[-1] if words else ""


def check_page_labels(book: Path, jobs: int = 6) -> dict:
    """The page labels of the book equal the page's index (numbering continuous from 1), and the number printed at the
    foot of every page is the page's own. The printed number is the last word, in the order of the content stream
    (pdftotext -raw), of the strip at the bottom centre: the book stamps its number over the note's own "k / n", after
    the page's text, so that it is the last thing drawn. A page with no number there (the title page) is listed, not
    counted as wrong."""
    from concurrent.futures import ThreadPoolExecutor
    reader = PdfReader(book)
    n = len(reader.pages)
    labels = list(reader.page_labels)
    label_bad = [i + 1 for i, lab in enumerate(labels) if lab != str(i + 1)]
    box = reader.pages[0].mediabox
    size = (float(box.width), float(box.height))
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        last = list(pool.map(lambda i: last_word_at_foot(book, i, size), range(1, n + 1)))
    ok, none, wrong = 0, [], []
    for i, word in enumerate(last, 1):
        if word == str(i):
            ok += 1
        elif not word.isdigit():
            none.append(i)
        else:
            wrong.append((i, word))
    return {"pages": n, "labels_equal_index": not label_bad, "labels_wrong": label_bad[:10],
            "printed_equal_label": ok, "printed_none_found": len(none), "printed_none_pages": none[:12],
            "printed_other": len(wrong), "printed_other_pages": wrong[:6]}


ROMAN = re.compile(r"(?P<numeral>[IVXLCDM]+)\.\s+(?P<title>\S.*)")


def outline_top(reader) -> list[tuple[str, int]]:
    """The entries of the top level of a PDF's outline: (title, 0-based page)."""
    return [(item.title, reader.get_destination_page_number(item)) for item in reader.outline if not isinstance(item, list)]


def cut_chapters(pdf: Path, out_dir: Path, title: str) -> list[dict]:
    """Cut a book at the top level of its outline into front-matter.pdf, <numeral>.pdf for every chapter (an entry titled
    "I. The theorems") and back-matter.pdf. Every piece keeps its part of the outline, and its page labels are the printed
    (global) numbers of the book; a link into another piece is dropped by the cut (a site's importer may turn it into a
    link to the site). Returns [{"file", "part", "first_page", "last_page"}], the file relative to out_dir's parent."""
    import shutil
    from pypdf import PdfReader, PdfWriter
    reader = PdfReader(pdf)
    n = len(reader.pages)
    top = outline_top(reader)
    chapters = [(t, p) for t, p in top if ROMAN.fullmatch(t)]
    if not chapters:
        raise ValueError("the outline of the book has no chapter (an entry titled like \"I. Title\")")
    after = [p for t, p in top if p > chapters[-1][1] and not ROMAN.fullmatch(t)]
    back = after[0] if after else n
    parts = [("front-matter", "Front matter", 0, chapters[0][1])]
    for k, (t, p) in enumerate(chapters):
        m = ROMAN.fullmatch(t)
        parts.append((m["numeral"], f"Chapter {m['numeral']}. {m['title']}", p, chapters[k + 1][1] if k + 1 < len(chapters) else back))
    if back < n:
        parts.append(("back-matter", "Back matter", back, n))
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    out = []
    for name, ptitle, a, b in parts:
        w = PdfWriter()
        w.append(reader, pages=(a, b), import_outline=True)
        w.set_page_label(0, b - a - 1, style="/D", start=a + 1)
        w.add_metadata({"/Title": f"{title}. {ptitle}"})
        f = out_dir / f"{name}.pdf"
        with open(f, "wb") as fh:
            w.write(fh)
        out.append({"file": str(f.relative_to(out_dir.parent)), "part": ptitle, "first_page": a + 1, "last_page": b})
    return out


def main(argv=None) -> int:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("book", type=Path)
    cli.add_argument("notes", type=Path, nargs="+", help="source PDFs from the included note directories")
    args = cli.parse_args(argv)
    print(json.dumps(check_note_links(args.book, {p.parent.name: p for p in args.notes}), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
