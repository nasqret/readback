"""The "web" section of readback.json (or of a file given with --config), with the defaults.

Nothing project-specific is in the defaults: a workspace without a "web" section gets a site that names the
workspace, says what a Readback reading is, and shows what the workspace contains. Every key is optional.

    "web": {
      "title": "The theorem of X, read as mathematics",      # *words* in it are emphasised
      "kicker": "A reading of a formal proof · a working draft",
      "lead": "Two or three sentences under the title.",       # [text](url) makes a link
      "status": "One sentence on where things stand",         # default: computed from the workspace
      "note": "What this is, and what it does not say",       # the box under the hero; default: a caution
      "site_url": "https://owner.github.io/repo",
      "repository": "owner/repo",                               # links of the footer and the sources
      "publishing_repository": "owner/repo",                    # the public repository: editions, stamps, workflow
      "artifact": {"repository": "https://github.com/o/lean", "title": "...", "text": "...", "edition": "..."},
      "sources": [{"href": "...", "title": "...", "text": "...", "path": "README.md" | "stamp": "free text"}],
      "earlier": {"title": "Earlier materials", "text": "...", "items": [{"href", "title", "text", "path"}]},
      "figure": {"recipe": "constellation" | "zeta-critical-line" | "none" | "path/to/own.svg", "t_max": 80,
                 "caption": "for a recipe that has none"},
      "screenshot": {"page": "note-x.html", "alt": "...", "width": 1500, "height": 950, "scale": 2, "eval": "JS"},
      "accent": {"night": "#0b1020", "accent": "#4f46e5", "arith": "#c2410c", "est": "#7c3aed", "ana": "#0891b2",
                 "dest": "#e11d48", "ok": "#047857"},
      "google_font": "Inter",
      "documents": [{"id": "catalogue", "src": "book/handout/catalogue-full.pdf", "title": "...", "text": "...",
                     "colour": "dest"}],
      "texts": {"browse": "...", "handout": "...", "reading": "...", "front": "...", "editions": "..."},
      "facts": {"catalogue_entries": {"glob": "book/plan/catalogue/part-*.json", "sum_len_of": "declarations"}},
      "private": {"scrub": "/path/outside/the/repository.json", "leak_patterns": "/path/patterns.txt"}
    }

"private" is read by the import only and is removed from the copy of the configuration that goes into the public
repository.
"""
from __future__ import annotations

import copy
import re
from pathlib import Path

from .util import jload

ACCENT = {"night": "#0b1020", "accent": "#4f46e5", "arith": "#c2410c", "est": "#7c3aed", "ana": "#0891b2",
          "dest": "#e11d48", "ok": "#047857"}

DEFAULTS = {
    "title": None,                                  # default: "<workspace name>, read as mathematics"
    "title_em": None,
    "kicker": "A Readback reading of a Lean artifact · a working draft",
    "lead": None,
    "status": None,
    "note": ("A working draft, read by AI agents and checked by programs; no mathematician has refereed it. "
             "The formal text it reads is a claim about a kernel and a statement; whether the statement means what a "
             "headline says is a separate question. Nothing here settles correctness."),
    "site_url": None,
    "repository": None,
    "publishing_repository": None,
    "artifact": {},
    "sources": [],
    "earlier": None,
    "footer": None,
    "figure": {"recipe": "constellation"},
    "screenshot": {},
    "accent": {},
    "google_font": None,
    "documents": [],
    "texts": {},
    "facts": {},
    "private": {},
    "edition_prefix": "feat(writeup): edition",
    "licence": None,                                 # {"text": "...", "href": "..."}
    "browse_max_mib": 100,
}


class ConfigError(Exception):
    pass


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict) and k in ("figure", "screenshot", "accent", "texts", "facts", "private", "artifact"):
            out[k] = {**out[k], **v}
        else:
            out[k] = copy.deepcopy(v)
    return out


def load(ws: Path, config_file: Path | None = None) -> dict:
    """The web configuration of a workspace: defaults, then the "web" section of readback.json, then the file given
    with --config (which may hold the section itself or {"web": section})."""
    ws = Path(ws)
    rb = jload(ws / "readback.json", {}) or {}
    cfg = _merge(DEFAULTS, rb.get("web") or {})
    if config_file is not None:
        extra = jload(config_file)
        if not isinstance(extra, dict):
            raise ConfigError(f"{config_file} is not a JSON object")
        cfg = _merge(cfg, extra.get("web", extra))
    cfg["accent"] = {**ACCENT, **cfg["accent"]}
    name = rb.get("name") or ws.resolve().name
    cfg["_name"] = name
    if not cfg["title"]:
        cfg["title"] = f"{name}, read as mathematics"
    for key in ("site_url",):
        if cfg.get(key):
            cfg[key] = cfg[key].rstrip("/")
    for key in ("repository", "publishing_repository"):
        v = cfg.get(key)
        if v and not re.fullmatch(r"[\w.-]+/[\w.-]+", v):
            raise ConfigError(f'web.{key} must be "owner/name", not {v!r}')
    if not cfg["repository"]:
        cfg["repository"] = cfg["publishing_repository"]
    if not cfg["publishing_repository"]:
        cfg["publishing_repository"] = cfg["repository"]
    fig = cfg["figure"]
    if not isinstance(fig, dict):
        cfg["figure"] = {"recipe": str(fig)}
    cfg["figure"].setdefault("recipe", "constellation")
    for d in cfg["documents"]:
        if not (d.get("id") and d.get("src") and d.get("title")):
            raise ConfigError('every entry of web.documents needs "id", "src" and "title"')
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", d["id"]):
            raise ConfigError(f"web.documents id {d['id']!r}: lower-case letters, digits, - and _ only")
        d.setdefault("file", d["id"] + ".pdf")
        d.setdefault("colour", "dest")
    return cfg


def public_copy(cfg: dict) -> dict:
    """The configuration as it goes into the public repository: without the private keys and the derived ones."""
    out = {k: v for k, v in cfg.items() if not k.startswith("_") and k != "private"}
    return {"web": out}
