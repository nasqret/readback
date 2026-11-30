"""The write-up section of the README of the publishing repository: a dashboard made from the import, not typed.

The section stands between two marker lines and is replaced in place; the rest of the README is left alone. Without a
README one is made.
"""
from __future__ import annotations

from pathlib import Path

from .util import jload, mb, plain

START = "<!-- readback-web:start -->"
END = "<!-- readback-web:end -->"


def section(cfg: dict, man: dict, eds: dict) -> str:
    site = cfg.get("site_url")
    cur = eds["current"]
    docs, reading, browse = man.get("documents") or {}, man.get("reading"), man.get("browse")
    notes, units = man.get("notes") or [], man.get("units") or []
    with_note = {n["unit"] for n in notes}
    link = (lambda path, text: f"[{text}]({site}/{path})") if site else (lambda path, text: f"[{text}]({path})")
    bar = []
    if browse:
        bar.append(f"**{link('writeup/browse/', 'Browse the proof')}**")
    if "handout.pdf" in docs:
        bar.append(f"**{link('writeup/handout.pdf', 'Read the handout (PDF)')}**")
    if reading:
        bar.append(link("writeup/" + reading["file"], "the reading edition (PDF)"))
    bar.append(link("writeup/#editions", "every edition"))
    lines = [START, f"## The write-up, edition {cur['edition']}", "",
             "> [!IMPORTANT]", f"> {plain(cfg['note'])}" if cfg.get("note") else "> A working draft, read by AI agents and checked by programs.",
             ">", "> " + " · ".join(bar), "",
             "| | |", "|---|---|",
             f"| Edition | {cur['edition']}, {cur['date'][:10]} (UTC), {len(eds['editions']) + (0 if cur.get('commit') else 1)} in all |",
             f"| Notes | {len(notes)} on {len(with_note)} of {len(units) or len(with_note)} units |"]
    if "handout.pdf" in docs:
        d = docs["handout.pdf"]
        lines.append(f"| Handout | {d['pages']:,} pages, {mb(d['bytes'])}, SHA-256 `{d['sha256'][:16]}` |")
    if reading:
        lines.append(f"| Reading edition | {reading['pages']:,} pages, {mb(reading['bytes'])}{', light' if reading.get('light') else ''} |")
    if browse:
        lines.append(f"| Browsable proof | {browse['pages']} pages, {mb(browse['bytes'])} |")
    art = man.get("artifact")
    if art and art.get("repository"):
        lines.append(f"| Lean artifact | [{art['repository'].split('github.com/')[-1]}]({art['repository']}) at `{art['commit'][:7]}` |")
    for name, value in (man.get("facts") or {}).items():
        lines.append(f"| {name.replace('_', ' ').capitalize()} | {value:,} |")
    lines += ["", "Every number above is read from `writeup/MANIFEST.json` and `writeup/editions.json` when the write-up is "
              "imported. A file is checked with `shasum -a 256`.", END]
    return "\n".join(lines)


def write(repo: Path, cfg: dict) -> Path:
    repo = Path(repo)
    man, eds = jload(repo / "writeup" / "MANIFEST.json"), jload(repo / "writeup" / "editions.json")
    if not man or not eds:
        raise SystemExit("web readme: writeup/MANIFEST.json or editions.json is missing; run `web import` first")
    text = section(cfg, man, eds)
    path = repo / "README.md"
    old = path.read_text(encoding="utf-8") if path.exists() else f"# {plain(cfg['title'])}\n\n"
    if START in old and END in old:
        a, b = old.index(START), old.index(END) + len(END)
        new = old[:a] + text + old[b:]
    else:
        new = old.rstrip("\n") + "\n\n" + text + "\n"
    path.write_text(new, encoding="utf-8")
    return path
