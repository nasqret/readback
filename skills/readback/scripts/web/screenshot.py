"""The screenshot of the reading mode of the browsable proof, over the Chrome DevTools protocol.

Needs Chrome (or Chromium) and node 22 or later (its global WebSocket); both are detected at run time, and without
either the site is built without the screenshot (the hero then has the figure alone). The browsable proof is served from
a local HTTP server on a free port, because the reading mode fetches the PDF pages and the structured proofs.

web.screenshot: {"page": "note-x.html", "width": 1500, "height": 950, "scale": 2, "wait_ms": 2500, "eval": "JS",
                 "ready": "JS", "alt": "..."} ; "page" defaults to the first note page of the site.
The result is assets/screens/reading-mode.webp and reading-mode.json (page, title, edition, date, width, height).
"""
from __future__ import annotations

import functools
import http.server
import json
import os
import re
import shutil
import subprocess
import threading
from pathlib import Path

from .util import ASSETS, jdump, jload

CHROME_CANDIDATES = ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                     "/Applications/Chromium.app/Contents/MacOS/Chromium", "google-chrome", "google-chrome-stable",
                     "chromium", "chromium-browser", "chrome"]


def find_chrome():
    env = os.environ.get("READBACK_CHROME")
    if env and (Path(env).exists() or shutil.which(env)):
        return env
    for c in CHROME_CANDIDATES:
        if Path(c).is_file():
            return c
        if shutil.which(c):
            return shutil.which(c)
    return None


def find_node():
    """node with a global WebSocket (22 or later), or None."""
    node = shutil.which("node")
    if not node:
        return None
    r = subprocess.run([node, "-e", "process.exit(typeof WebSocket==='function'?0:1)"], capture_output=True)
    return node if r.returncode == 0 else None


def available() -> str | None:
    """None when a screenshot can be taken, otherwise the reason it cannot."""
    if not find_chrome():
        return "no Chrome or Chromium (set READBACK_CHROME)"
    if not find_node():
        return "no node 22 or later with a global WebSocket"
    return None


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def serve(directory: Path):
    handler = functools.partial(_Quiet, directory=str(directory))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def default_page(browse: Path) -> str | None:
    pages = sorted(p.name for p in browse.glob("note-*.html"))
    return pages[0] if pages else None


def take(repo: Path, cfg: dict, edition: dict, out_dir: Path | None = None, page: str | None = None) -> dict | None:
    """Photograph a page of repo/writeup/browse/ into repo/assets/screens/; returns the record or None."""
    why = available()
    if why:
        print(f"screenshot: skipped, {why}")
        return None
    browse = Path(repo) / "writeup" / "browse"
    if not (browse / "index.html").is_file():
        print("screenshot: skipped, the write-up has no browsable proof (writeup/browse/)")
        return None
    sc = cfg.get("screenshot") or {}
    page = page or sc.get("page") or default_page(browse)
    if not page or not (browse / page).is_file():
        print(f"screenshot: skipped, {page or 'no note page'} is not in writeup/browse/")
        return None
    out_dir = Path(out_dir or Path(repo) / "assets" / "screens")
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / "reading-mode.webp"
    srv = serve(browse)
    try:
        url = f"http://127.0.0.1:{srv.server_address[1]}/{page}"
        cmd = [find_node(), str(ASSETS / "cdp-shot.mjs"), "--chrome", find_chrome(), "--url", url, "--out", str(target),
               "--width", str(sc.get("width", 1500)), "--height", str(sc.get("height", 950)),
               "--scale", str(sc.get("scale", 2)), "--wait", str(sc.get("wait_ms", 2500)), "--format", "webp"]
        for k in ("eval", "ready"):
            if sc.get(k):
                cmd += [f"--{k}", sc[k]]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    finally:
        srv.shutdown()
    if r.returncode != 0:
        print(f"screenshot: failed ({r.stderr.strip()[:200]})")
        return None
    info = json.loads(r.stdout.strip().splitlines()[-1])
    title = (info.get("title") or "").rsplit(" · ", 1)[0].strip() or page          # "Note title · site name"
    rec = {"page": page, "page_title": title, "edition": edition["edition"], "date": edition["date"][:10],
           "width": info["width"], "height": info["height"], "file": "reading-mode.webp", "bytes": info["bytes"]}
    jdump(out_dir / "reading-mode.json", rec)
    return rec
