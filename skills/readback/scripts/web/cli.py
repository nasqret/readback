#!/usr/bin/env python3
"""The project website of a Readback workspace.

    cli.py build WS --out DIR [--config FILE] [--site DIR] [--public-clone DIR] [--edition "N: what"] [--screenshot]
    cli.py import WS --repo PUB [--config FILE] [--site DIR] [--public-clone DIR] [--edition "N: what"]
    cli.py figure WS --repo PUB [--recipe R] [--t-max T]
    cli.py screenshot --repo PUB [--page note-x.html]
    cli.py readme --repo PUB
    cli.py render --repo PUB --out DIR            # no workspace needed: this is what the Pages workflow runs
    cli.py publish-template --repo PUB [--ws WS] [--only generator|workflow|script]
    cli.py config WS [--config FILE]              # the resolved configuration

`build` is the local preview: it stages an import in a temporary repository, makes the figure (and, with --screenshot,
the photograph of the reading mode) and renders the site into DIR. The publishing flow uses the other commands one by
one (see references/web.md). Standard library only; pypdf, Chrome and node are optional.

Wiring in rb.py: `rb.py web <subcommand> ...` calls web.cli.main(argv) with the workspace as the first argument.
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
sys.dont_write_bytecode = True

from web import collect, config, figures, readme, render, screenshot  # noqa: E402
from web.util import ASSETS, jdump, jload, fill  # noqa: E402


def _cfg(args, ws=None):
    ws = Path(ws or getattr(args, "ws", None) or ".")
    return config.load(ws, Path(args.config) if getattr(args, "config", None) else None)


def _guard(cfg, args):
    return collect.Guard(cfg.get("private"), getattr(args, "scrub", None), getattr(args, "leak_patterns", None))


def _clone(args):
    c = getattr(args, "public_clone", None) or os.environ.get("PUBLIC_CLONE")
    return Path(c).expanduser() if c else None


def do_import(args, cfg, repo: Path) -> dict:
    ws = Path(args.ws)
    man = collect.import_workspace(ws, repo, cfg, clone=_clone(args), edition=args.edition, site_dir=args.site,
                                   guard=_guard(cfg, args), no_reading=args.no_reading, no_browse=args.no_browse,
                                   no_sources=args.no_sources)
    jdump(repo / "web.json", config.public_copy(cfg))
    return man


def do_figure(ws: Path, repo: Path, cfg: dict) -> dict:
    svg, facts, caption = figures.make(ws, cfg, base=repo)
    fig = repo / "assets" / "figures"
    if svg is None:
        for f in ("hero.svg", "hero.json"):
            if (fig / f).exists():
                (fig / f).unlink()
        return facts
    fig.mkdir(parents=True, exist_ok=True)
    (fig / "hero.svg").write_text(svg, encoding="utf-8")
    jdump(fig / "hero.json", {**facts, "caption": caption})
    return facts


def cmd_import(args) -> int:
    cfg = _cfg(args, args.ws)
    man = do_import(args, cfg, Path(args.repo))
    cur = jload(Path(args.repo) / "writeup" / "editions.json")["current"]
    print(f"import: {len(man['notes'])} notes, {len(man['units'])} units, {len(man['files'])} files; "
          f"handout {'%d pages' % man['documents']['handout.pdf']['pages'] if 'handout.pdf' in man['documents'] else 'none'}; "
          f"reading {'yes' if man['reading'] else 'no'}; browse {'yes' if man['browse'] else 'no'}; "
          f"edition {cur['edition']}" + (f" (commit {cur['commit'][:7]})" if cur.get("commit") else " (not yet published)"))
    return 0


def cmd_figure(args) -> int:
    cfg = _cfg(args, args.ws)
    if args.recipe:
        cfg["figure"]["recipe"] = args.recipe
    if args.t_max:
        cfg["figure"]["t_max"] = args.t_max
    facts = do_figure(Path(args.ws), Path(args.repo), cfg)
    print("figure: " + ", ".join(f"{k}={v}" for k, v in facts.items() if k in ("recipe", "units", "edges", "chapters", "t_max", "n_zeros", "svg_bytes")))
    return 0


def cmd_screenshot(args) -> int:
    repo = Path(args.repo)
    cfg = config.load(repo, Path(args.config) if args.config else None) if not (repo / "web.json").is_file() else \
        config.load(repo, repo / "web.json")
    cur = (jload(repo / "writeup" / "editions.json") or {}).get("current")
    if not cur:
        print("screenshot: no writeup/editions.json; run `web import` first")
        return 1
    rec = screenshot.take(repo, cfg, cur, page=args.page)
    if rec:
        print(f"screenshot: assets/screens/reading-mode.webp, {rec['width']}x{rec['height']}, {rec['bytes'] / 1e3:.0f} kB, page {rec['page']}")
    return 0


def cmd_readme(args) -> int:
    repo = Path(args.repo)
    cfg = config.load(repo, repo / "web.json" if (repo / "web.json").is_file() else None)
    print(f"readme: {readme.write(repo, cfg)}")
    return 0


def cmd_render(args) -> int:
    repo = Path(args.repo)
    cf = Path(args.config) if args.config else (repo / "web.json")
    cfg = config.load(repo, cf if cf.is_file() else None)
    res = render.render(repo, cfg, Path(args.out), extra_root=args.extra_root)
    print(f"site: {args.out}, {res['files']} files, {res['bytes'] / 2**20:.1f} MiB"
          + (" -- BROKEN LINKS: " + "; ".join(res["broken"]) if res["broken"] else ""))
    return 1 if res["broken"] else 0


def cmd_build(args) -> int:
    ws = Path(args.ws)
    cfg = _cfg(args, ws)
    stage = Path(args.stage) if args.stage else Path(tempfile.mkdtemp(prefix="rb-web-stage-"))
    try:
        stage.mkdir(parents=True, exist_ok=True)
        man = do_import(args, cfg, stage)
        if args.repo_assets:                      # keep the screenshot of an earlier run
            for sub in ("screens",):
                src = Path(args.repo_assets) / "assets" / sub
                if src.is_dir():
                    shutil.copytree(src, stage / "assets" / sub, dirs_exist_ok=True)
        try:
            facts = do_figure(ws, stage, cfg)
        except ValueError as exc:
            print(f"figure: skipped, {exc}")
            facts = {}
        if args.screenshot:
            screenshot.take(stage, cfg, jload(stage / "writeup" / "editions.json")["current"])
        res = render.render(stage, cfg, Path(args.out), extra_root=args.extra_root)
        cur = jload(stage / "writeup" / "editions.json")["current"]
        print(f"build: {args.out}, {res['files']} files, {res['bytes'] / 2**20:.1f} MiB; edition {cur['edition']}; "
              f"figure {facts.get('recipe', 'none')}; {len(man['notes'])} notes"
              + (" -- BROKEN LINKS: " + "; ".join(res["broken"]) if res["broken"] else ""))
        return 1 if res["broken"] else 0
    finally:
        if not args.stage:
            shutil.rmtree(stage, ignore_errors=True)


GENERATOR = ["scripts/web/{}".format(n) for n in ("__init__.py", "cli.py", "collect.py", "config.py", "editions.py", "figures.py",
                                                  "pdfsplit.py", "readme.py", "render.py", "screenshot.py", "stamps.py", "util.py")] \
    + ["scripts/book_outline.py"]


def cmd_template(args) -> int:
    repo = Path(args.repo)
    ws = Path(args.ws) if args.ws else None
    cfg = config.load(ws, Path(args.config) if args.config else None) if ws else \
        config.load(repo, repo / "web.json" if (repo / "web.json").is_file() else None)
    only = args.only
    wrote = []
    if only in ("all", "generator"):
        dest = repo / "tools" / "readback-web"
        for rel in GENERATOR:
            (dest / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(SCRIPTS / rel[len("scripts/"):], dest / rel)     # SCRIPTS: skills/readback/scripts, or a workspace's tools/
        (dest / "assets" / "web").mkdir(parents=True, exist_ok=True)
        for f in ("site.css", "home.html", "writeup.html"):
            shutil.copy2(ASSETS / f, dest / "assets" / "web" / f)
        jdump(repo / "web.json", config.public_copy(cfg))
        wrote.append(str(dest))
    if only in ("all", "workflow"):
        repository = cfg.get("publishing_repository")
        if not repository:
            raise SystemExit("web publish-template: web.publishing_repository is not set")
        wf = repo / ".github" / "workflows" / "pages.yml"
        wf.parent.mkdir(parents=True, exist_ok=True)
        wf.write_text(fill((ASSETS / "pages.yml").read_text(encoding="utf-8"),
                           {"repository": repository, "branch": args.branch}), encoding="utf-8")
        wrote.append(str(wf))
    if only in ("all", "script") and ws:
        repository = cfg.get("publishing_repository") or "OWNER/REPOSITORY"
        sh = ws / "tools" / "publish_web.sh"
        sh.parent.mkdir(parents=True, exist_ok=True)
        sh.write_text(fill((ASSETS / "publish.sh").read_text(encoding="utf-8"),
                           {"repository": repository, "site_url": cfg.get("site_url") or "https://OWNER.github.io/REPOSITORY",
                            "name": cfg["_name"]}), encoding="utf-8")
        sh.chmod(0o755)
        wrote.append(str(sh))
    print("publish-template: " + "; ".join(wrote))
    return 0


def cmd_config(args) -> int:
    import json
    print(json.dumps(_cfg(args, args.ws), ensure_ascii=False, indent=1))
    return 0


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="web", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p, ws=True, imp=False):
        if ws:
            p.add_argument("ws", help="the workspace")
        p.add_argument("--config", help='a JSON file with the "web" section (or {"web": ...}); overrides readback.json')
        if imp:
            p.add_argument("--site", help="the static site of the workspace (default WS/site)")
            p.add_argument("--public-clone", help="a full clone of the publishing repository (the editions); or PUBLIC_CLONE")
            p.add_argument("--edition", help='"N: what changed" (as in the commit message)')
            p.add_argument("--no-reading", action="store_true")
            p.add_argument("--no-browse", action="store_true")
            p.add_argument("--no-sources", action="store_true", help="do not copy the notes' sources and the structured proofs")
            p.add_argument("--scrub", help="JSON file with the private rewrites and the forbidden pattern")
            p.add_argument("--leak-patterns", help="file of regular expressions, one per line")
    p = sub.add_parser("build", help="a local preview of the site")
    common(p, imp=True)
    p.add_argument("--out", required=True)
    p.add_argument("--stage", help="keep the staged repository here (default: a temporary folder)")
    p.add_argument("--screenshot", action="store_true", help="photograph the reading mode (needs Chrome and node)")
    p.add_argument("--repo-assets", help="a repository whose assets/screens/ is reused")
    p.add_argument("--extra-root", help="a folder where files linked by the configuration (earlier materials) are looked for")
    p.set_defaults(fn=cmd_build)
    p = sub.add_parser("import", help="copy the write-up into the publishing repository")
    common(p, imp=True)
    p.add_argument("--repo", required=True)
    p.set_defaults(fn=cmd_import)
    p = sub.add_parser("figure", help="the figure of the hero")
    common(p)
    p.add_argument("--repo", required=True)
    p.add_argument("--recipe")
    p.add_argument("--t-max", type=float)
    p.set_defaults(fn=cmd_figure)
    p = sub.add_parser("screenshot", help="the photograph of the reading mode (Chrome and node)")
    common(p, ws=False)
    p.add_argument("--repo", required=True)
    p.add_argument("--page")
    p.set_defaults(fn=cmd_screenshot)
    p = sub.add_parser("readme", help="the write-up section of the README")
    common(p, ws=False)
    p.add_argument("--repo", required=True)
    p.set_defaults(fn=cmd_readme)
    p = sub.add_parser("render", help="render the site from the publishing repository (CI)")
    common(p, ws=False)
    p.add_argument("--repo", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--extra-root", help="a folder where files linked by the configuration (earlier materials) are looked for")
    p.set_defaults(fn=cmd_render)
    p = sub.add_parser("publish-template", help="the Pages workflow, the generator and the publish script")
    common(p, ws=False)
    p.add_argument("--repo", required=True)
    p.add_argument("--ws")
    p.add_argument("--only", choices=["all", "generator", "workflow", "script"], default="all")
    p.add_argument("--branch", default="main")
    p.set_defaults(fn=cmd_template)
    p = sub.add_parser("config", help="print the resolved configuration")
    common(p)
    p.set_defaults(fn=cmd_config)
    return ap


def main(argv=None) -> int:
    args = parser().parse_args(argv)
    try:
        return args.fn(args)
    except (config.ConfigError, collect.ImportRefused, collect.editions.EditionError) as exc:
        print(f"web: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
