"""Small helpers shared by the web generator: escaping, templates, dates, sizes, JSON, subprocesses."""
from __future__ import annotations

import datetime
import hashlib
import html
import json
import re
import shutil
import subprocess
from pathlib import Path

esc = html.escape
# The templates: skills/readback/assets/web in the skill; in a workspace (`rb.py init`, `upgrade`) they are copied beside the
# modules, into tools/web/, because the package already has that name there.
_SKILL_ASSETS = Path(__file__).resolve().parent.parent.parent / "assets" / "web"
ASSETS = _SKILL_ASSETS if _SKILL_ASSETS.is_dir() else Path(__file__).resolve().parent


def jload(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def jdump(path, obj) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def sha256(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def now_utc() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")


def mb(n: int) -> str:
    return f"{n / 1e6:.1f} MB" if n >= 1e5 else f"{n / 1e3:.0f} kB"


def when(stamp: str) -> str:
    """'2026-11-28T05:21Z' -> '28 Nov 2026, 05:21' (non-breaking spaces)."""
    d = datetime.datetime.strptime(stamp, "%Y-%m-%dT%H:%MZ")
    return f"{d.day}&nbsp;{d:%b}&nbsp;{d:%Y}, {d:%H:%M}"


def day(stamp: str) -> str:
    d = datetime.datetime.strptime(stamp[:10], "%Y-%m-%d")
    return f"{d.day}&nbsp;{d:%B}&nbsp;{d:%Y}"


def short_date(iso: str) -> str:
    d = datetime.date.fromisoformat(iso[:10])
    return f"{d.day}&nbsp;{d:%b}&nbsp;{d:%Y}"


def fill(template: str, values: dict) -> str:
    """Replace {{name}} by values[name]; a placeholder without a value is an error (nothing is left half-filled)."""
    def one(m):
        if m.group(1) not in values:
            raise KeyError(f"template placeholder {{{{{m.group(1)}}}}} has no value")
        return str(values[m.group(1)])
    return re.sub(r"\{\{([a-z_0-9]+)\}\}", one, template)


_LINK = re.compile(r"\[([^\]]+)\]\(((?:https?://|#|\.{0,2}/)[^)\s]*)\)")
_BOLD = re.compile(r"\*\*([^*\n]+)\*\*")
_EM = re.compile(r"(?<![\w*])\*([^*\n]+)\*(?![\w*])")


def rich(text: str, em: bool = False) -> str:
    """Plain text from a configuration, escaped; [text](url) becomes a link (http, https or relative), **word** becomes
    bold, and, when em,
    *word* becomes <em>word</em>. Nothing else is interpreted."""
    s = esc(text or "", quote=False)
    s = _LINK.sub(lambda m: f'<a href="{esc(m.group(2), quote=True)}">{m.group(1)}</a>', s)
    s = _BOLD.sub(r"<b>\1</b>", s)
    if em:
        s = _EM.sub(r"<em>\1</em>", s)
    return s


def plain(text: str) -> str:
    return re.sub(r"\*+([^*\n]+)\*+", r"\1", _LINK.sub(r"\1", text or ""))


def run(cmd, cwd=None, check=False, timeout=None) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=check, timeout=timeout)


def have(tool: str) -> bool:
    return shutil.which(tool) is not None


def pdf_pages(path) -> int:
    """The number of pages of a PDF: pdfinfo when present, otherwise a count of the page objects in the file."""
    path = Path(path)
    if have("pdfinfo"):
        r = run(["pdfinfo", str(path)])
        m = re.search(r"^Pages:\s+(\d+)", r.stdout, re.M)
        if m:
            return int(m.group(1))
    data = path.read_bytes()
    counts = [int(x) for x in re.findall(rb"/Type\s*/Pages\b[^>]*?/Count\s+(\d+)", data)]
    return max(counts) if counts else len(re.findall(rb"/Type\s*/Page\b(?!s)", data))


def pdf_facts(path) -> dict:
    path = Path(path)
    return {"pages": pdf_pages(path), "bytes": path.stat().st_size, "sha256": sha256(path)}
