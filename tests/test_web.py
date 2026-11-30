#!/usr/bin/env python3
"""Tests of the project website generator (skills/readback/scripts/web/): configuration, figures, stamps, editions,
import with the leak guard, rendering with the link check, the README section and the templates.

    python3 tests/test_web.py            # standard library only; Chrome and node are not needed
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
import xml.dom.minidom
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "skills" / "readback" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.dont_write_bytecode = True
os.environ["READBACK_CONFIG"] = os.devnull

from web import collect, config, editions, figures, readme, render, screenshot, stamps, util  # noqa: E402
from web import cli  # noqa: E402

CLI = SCRIPTS / "web" / "cli.py"
PDF = (b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
       b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]>>endobj\ntrailer<</Root 1 0 R/Size 4>>\n%%EOF\n")


def git(cwd, *args, env=None):
    e = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.org", "GIT_COMMITTER_NAME": "t",
         "GIT_COMMITTER_EMAIL": "t@example.org", **(env or {})}
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, check=True, env=e).stdout


def make_workspace(root: Path, leak_in_site: str = "") -> Path:
    ws = root / "ws"
    (ws / "reading" / "ledger").mkdir(parents=True)
    units = [{"id": str(i), "title": f"Unit {i}", "members": [f"M{i}:{j}:1" for j in range(i + 1)],
              "imports": [str(i - 1)] if i > 1 else []} for i in range(1, 8)]
    (ws / "reading" / "ledger" / "units.json").write_text(json.dumps({"units": units}), encoding="utf-8")
    (ws / "readback.json").write_text(json.dumps({
        "name": "Small theorem", "artifact": {"commit": "a" * 40, "url": "https://github.com/o/lean/blob/{commit}/{path}",
                                              "root_module": "Main"},
        "book": {"chapters": [{"numeral": "I", "title": "First", "units": ["1", "2"]},
                              {"numeral": "II", "title": "Second", "units": ["3"]}]}}), encoding="utf-8")
    for slug, unit in (("alpha", 1), ("beta", 3)):
        d = ws / "notes" / slug
        d.mkdir(parents=True)
        (d / "spec.json").write_text(json.dumps({"unit": str(unit), "title": slug.title()}), encoding="utf-8")
        (d / f"{slug}.tex").write_text("\\documentclass{article}\\begin{document}x\\end{document}", encoding="utf-8")
    site = ws / "site"
    site.mkdir()
    (site / "index.html").write_text('<html><body><a href="note-alpha.html">a</a></body></html>', encoding="utf-8")
    (site / "note-alpha.html").write_text(f"<html><title>Alpha · small</title><body>{leak_in_site}</body></html>", encoding="utf-8")
    (ws / "book").mkdir()
    (ws / "book" / "book.pdf").write_bytes(PDF)
    return ws


class Config(unittest.TestCase):
    def test_defaults_name_the_workspace_and_no_project(self):
        with tempfile.TemporaryDirectory() as t:
            ws = make_workspace(Path(t))
            cfg = config.load(ws)
            self.assertEqual(cfg["title"], "Small theorem, read as mathematics")
            self.assertEqual(cfg["figure"]["recipe"], "constellation")
            self.assertEqual(cfg["accent"]["accent"], "#4f46e5")

    def test_no_project_specific_text_in_the_generator(self):
        words = re.compile(r"riemann|alp[oö]ge|grh|sernau|atlas|nasqret|zero-free", re.I)
        files = list((SCRIPTS / "web").glob("*.py")) + list((ROOT / "skills/readback/assets/web").glob("*"))
        for f in files:
            if f.suffix in (".py", ".html", ".css", ".yml", ".sh", ".mjs"):
                text = f.read_text(encoding="utf-8")
                if f.name == "figures.py":                       # the zeta recipe is the one place that names the function
                    text = re.sub(r"[^\n]*[Rr]iemann[^\n]*", "", text)
                self.assertIsNone(words.search(text), f"{f.name}: {words.search(text)}")

    def test_config_file_overrides_and_private_stays_private(self):
        with tempfile.TemporaryDirectory() as t:
            ws = make_workspace(Path(t))
            f = Path(t) / "web.json"
            f.write_text(json.dumps({"web": {"title": "T", "publishing_repository": "o/r", "private": {"scrub": "/x"},
                                              "accent": {"accent": "#111111"}}}), encoding="utf-8")
            cfg = config.load(ws, f)
            self.assertEqual((cfg["title"], cfg["repository"], cfg["accent"]["accent"], cfg["accent"]["ok"]),
                             ("T", "o/r", "#111111", "#047857"))
            pub = config.public_copy(cfg)["web"]
            self.assertNotIn("private", pub)
            self.assertNotIn("_name", pub)
            with self.assertRaises(config.ConfigError):
                f.write_text(json.dumps({"web": {"publishing_repository": "not a repo"}}), encoding="utf-8")
                config.load(ws, f)

    def test_rich_text_is_escaped(self):
        self.assertEqual(util.rich("a <b> & [c](https://x.org/y)"), 'a &lt;b&gt; &amp; <a href="https://x.org/y">c</a>')
        self.assertEqual(util.rich("**b** *e*", em=True), "<b>b</b> <em>e</em>")
        self.assertNotIn("href", util.rich("[x](javascript:alert(1))"))


class Figures(unittest.TestCase):
    def test_constellation_is_computed_and_deterministic(self):
        with tempfile.TemporaryDirectory() as t:
            ws = make_workspace(Path(t))
            a, fa, cap = figures.constellation(ws, {})
            b, fb, _ = figures.constellation(ws, {})
            self.assertEqual(a, b)
            xml.dom.minidom.parseString(a)
            self.assertEqual((fa["units"], fa["edges"], fa["chapters"], fa["units_with_note"]), (7, 6, 2, 2))
            self.assertIn("7 units", cap)
            self.assertEqual(fa["members_total"], sum(range(2, 9)))
            self.assertEqual(fa["stars_are"], "decoration, not data")

    def test_zeta_critical_line_records_its_checks(self):
        svg, facts, cap = figures.zeta_critical_line(30.0, dt=0.01)
        xml.dom.minidom.parseString(svg)
        self.assertEqual(facts["n_zeros"], 3)
        for got, want in zip(facts["zeros"], (14.134725, 21.022040, 25.010858)):
            self.assertAlmostEqual(got, want, places=5)
        self.assertLess(facts["checks"]["max_abs_zeta_at_zeros"], 1e-6)
        self.assertEqual(facts["checks"]["two_searches_agree"]["scan_step"], 0.05)
        self.assertIn("3 zeros", cap)
        with self.assertRaises(ValueError):
            figures.zeta_critical_line(5.0)

    def test_none_custom_and_unknown_recipes(self):
        with tempfile.TemporaryDirectory() as t:
            ws = make_workspace(Path(t))
            self.assertEqual(figures.make(ws, {"figure": {"recipe": "none"}})[0], None)
            own = Path(t) / "own.svg"
            own.write_text('<?xml version="1.0"?><svg xmlns="http://www.w3.org/2000/svg"/>', encoding="utf-8")
            svg, facts, cap = figures.make(ws, {"figure": {"recipe": str(own), "caption": "mine"}})
            self.assertEqual((facts["recipe"], cap), ("custom", "mine"))
            self.assertFalse(svg.startswith("<?xml"))
            with self.assertRaises(ValueError):
                figures.make(ws, {"figure": {"recipe": "nothing.svg"}})


class Git(unittest.TestCase):
    def repo(self, t):
        r = Path(t) / "pub"
        r.mkdir()
        git(r, "init", "-q", "-b", "main")
        return r

    def test_stamps_local_and_public(self):
        with tempfile.TemporaryDirectory() as t:
            r = self.repo(t)
            (r / "a.txt").write_text("a", encoding="utf-8")
            git(r, "add", "-A")
            git(r, "commit", "-q", "-m", "first")
            sha = git(r, "rev-parse", "HEAD").strip()
            local = stamps.Stamper(r, "o/r", env={})
            self.assertIn("local build", local.stamp("a.txt", edition=3, date="2026-11-28"))
            self.assertNotIn(sha[:7], local.stamp("a.txt"))
            pub = stamps.Stamper(r, "o/r", env={"GITHUB_REPOSITORY": "o/r", "GITHUB_SHA": sha})
            self.assertIn(f"https://github.com/o/r/commit/{sha}", pub.stamp("a.txt", edition=3, date="2026-11-28"))
            self.assertNotIn("local build", pub.stamp("a.txt"))
            other = stamps.Stamper(r, "o/r", env={"GITHUB_REPOSITORY": "x/y"})
            self.assertIn("local build", other.stamp("a.txt"))
            self.assertEqual(stamps.Stamper(Path(t), "o/r", env={}).last_commit("a.txt"), (None, None))

    def test_editions_from_the_history(self):
        with tempfile.TemporaryDirectory() as t:
            r = self.repo(t)
            (r / "writeup").mkdir()
            for i, msg in enumerate(["feat(writeup): the first write-up", "feat(writeup): edition 2: more notes",
                                     "chore: something else", "feat(writeup): edition 3: fixes"], 1):
                (r / "writeup" / "handout.pdf").write_bytes(PDF + b"%" * i)
                (r / f"f{i}").write_text(str(i), encoding="utf-8")
                git(r, "add", "-A")
                git(r, "commit", "-q", "-m", msg)
            pub = editions.published(r, None)
            self.assertEqual([e["edition"] for e in pub], [1, 2, 3])
            self.assertEqual(pub[1]["description"], "more notes")
            self.assertEqual(pub[0]["description"], "the first write-up")
            self.assertEqual(pub[2]["handout_sha256"], util.sha256(r / "writeup" / "handout.pdf"))
            self.assertNotEqual(pub[0]["handout_sha256"], pub[1]["handout_sha256"])
            rec = editions.record(r / "writeup" / "handout.pdf", "o/r", None, {"editions": pub}, None) if False else None
            (r / "writeup" / "handout.pdf").write_bytes(PDF + b"new")
            rec = editions.record(r / "writeup" / "handout.pdf", None, r, None, "4: next")
            self.assertEqual((rec["current"]["edition"], rec["current"]["commit"]), (4, None))
            with self.assertRaises(editions.EditionError):
                editions.record(r / "writeup" / "handout.pdf", None, r, None, "9: skipped")
            # an unchanged handout is the published edition, not a new one
            (r / "writeup" / "handout.pdf").write_bytes(PDF + b"%" * 4)
            self.assertEqual(editions.record(r / "writeup" / "handout.pdf", None, r, None, None)["current"]["edition"], 3)


class Site(unittest.TestCase):
    def build(self, t, **kw):
        ws = make_workspace(Path(t), **kw)
        repo = Path(t) / "pub"
        repo.mkdir()
        cfg = config.load(ws)
        cfg.update({"site_url": "https://o.github.io/r", "publishing_repository": "o/r", "repository": "o/r",
                    "earlier": {"title": "Before", "text": "old things", "items": [{"href": "old.pdf", "title": "Old", "text": "x"}]}})
        (repo / "old.pdf").write_bytes(PDF)
        man = collect.import_workspace(ws, repo, cfg)
        cli.do_figure(ws, repo, cfg)
        return ws, repo, cfg, man

    def test_import_render_and_links(self):
        with tempfile.TemporaryDirectory() as t:
            ws, repo, cfg, man = self.build(t)
            self.assertEqual([n["slug"] for n in man["notes"]], ["alpha", "beta"])
            self.assertEqual([c["numeral"] for c in man["chapters"]], ["I", "II"])
            self.assertEqual(man["documents"]["handout.pdf"]["pages"], 1)
            self.assertTrue(man["browse"]["files"] == 2 and man["reading"] is None)
            out = Path(t) / "out"
            res = render.render(repo, cfg, out, env={})
            self.assertEqual(res["broken"], [])
            home = (out / "index.html").read_text(encoding="utf-8")
            wu = (out / "writeup" / "index.html").read_text(encoding="utf-8")
            for page in (home, wu):
                self.assertNotIn("{{", page)
                self.assertNotIn("{notes", page)
            self.assertIn("Small theorem, read as mathematics", home)
            self.assertIn("local build", home)
            self.assertIn("2 notes on 2 of 7 units", home)
            self.assertIn('href="writeup/browse/note-alpha.html"', home)
            self.assertIn("Every edition", wu)
            self.assertIn(man["documents"]["handout.pdf"]["sha256"][:16], wu)
            self.assertTrue((out / "old.pdf").is_file())
            self.assertIn("<svg", home)

    def test_a_broken_link_is_reported(self):
        with tempfile.TemporaryDirectory() as t:
            ws, repo, cfg, man = self.build(t)
            cfg["sources"] = [{"href": "missing/file.pdf", "title": "Missing"}]
            res = render.render(repo, cfg, Path(t) / "out", env={})
            self.assertTrue(any("missing/file.pdf" in b for b in res["broken"]))

    def test_public_build_links_the_commit(self):
        with tempfile.TemporaryDirectory() as t:
            ws, repo, cfg, man = self.build(t)
            git(repo, "init", "-q", "-b", "main")
            git(repo, "add", "-A")
            git(repo, "commit", "-q", "-m", "feat(writeup): edition 1: first")
            sha = git(repo, "rev-parse", "HEAD").strip()
            out = Path(t) / "out"
            render.render(repo, cfg, out, env={"GITHUB_REPOSITORY": "o/r", "GITHUB_SHA": sha})
            home = (out / "index.html").read_text(encoding="utf-8")
            self.assertIn(f"https://github.com/o/r/commit/{sha}", home)
            self.assertNotIn("local build", home)

    def test_leak_guard_refuses_and_keeps_the_old_writeup(self):
        with tempfile.TemporaryDirectory() as t:
            ws, repo, cfg, man = self.build(t)
            before = util.sha256(repo / "writeup" / "MANIFEST.json")
            (ws / "site" / "note-alpha.html").write_text("<html>see /home/secretuser/x</html>", encoding="utf-8")
            pats = Path(t) / "leak.txt"
            pats.write_text("# patterns\nsecretuser\n", encoding="utf-8")
            with self.assertRaises(collect.ImportRefused):
                collect.import_workspace(ws, repo, cfg, guard=collect.Guard({}, leak_file=pats))
            self.assertEqual(util.sha256(repo / "writeup" / "MANIFEST.json"), before)
            scrub = Path(t) / "scrub.json"
            scrub.write_text(json.dumps({"scrub": [["secretuser", "user"]], "forbidden": "zzzz"}), encoding="utf-8")
            collect.import_workspace(ws, repo, cfg, guard=collect.Guard({}, scrub_file=scrub, leak_file=pats))
            self.assertNotIn("secretuser", (repo / "writeup" / "browse" / "note-alpha.html").read_text(encoding="utf-8"))

    def test_readme_section_is_replaced_in_place(self):
        with tempfile.TemporaryDirectory() as t:
            ws, repo, cfg, man = self.build(t)
            (repo / "README.md").write_text("# Mine\n\nbefore\n", encoding="utf-8")
            readme.write(repo, cfg)
            first = (repo / "README.md").read_text(encoding="utf-8")
            readme.write(repo, cfg)
            second = (repo / "README.md").read_text(encoding="utf-8")
            self.assertEqual(first, second)
            self.assertEqual(second.count(readme.START), 1)
            self.assertIn("before", second)
            self.assertIn("2 on 2 of 7 units", second)
            self.assertIn(man["documents"]["handout.pdf"]["sha256"][:16], second)

    def test_command_line_end_to_end(self):
        with tempfile.TemporaryDirectory() as t:
            ws = make_workspace(Path(t))
            out = Path(t) / "site"
            r = subprocess.run([sys.executable, str(CLI), "build", str(ws), "--out", str(out)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertTrue((out / "index.html").is_file() and (out / "writeup" / "index.html").is_file())
            self.assertNotIn("Traceback", r.stderr)


class Templates(unittest.TestCase):
    def test_publish_templates(self):
        with tempfile.TemporaryDirectory() as t:
            ws = make_workspace(Path(t))
            repo = Path(t) / "pub"
            repo.mkdir()
            f = Path(t) / "c.json"
            f.write_text(json.dumps({"web": {"publishing_repository": "o/r", "site_url": "https://o.github.io/r"}}), encoding="utf-8")
            r = subprocess.run([sys.executable, str(CLI), "publish-template", "--repo", str(repo), "--ws", str(ws), "--config", str(f)],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            wf = (repo / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
            self.assertIn("filter: blob:none", wf)
            self.assertIn("fetch-depth: 0", wf)
            self.assertIn("github.repository == 'o/r'", wf)
            self.assertIsNone(re.search(r"\{\{[a-z_]+\}\}", wf))
            sh = (ws / "tools" / "publish_web.sh").read_text(encoding="utf-8")
            for needle in ("OWNER_WORD", "leakscan", "shasum -a 256", "set -euo pipefail", "o/r", "https://o.github.io/r"):
                self.assertIn(needle, sh)
            self.assertIsNone(re.search(r"\{\{[a-z_]+\}\}", sh))
            self.assertEqual(subprocess.run(["bash", "-n", str(ws / "tools" / "publish_web.sh")]).returncode, 0)
            # without the owner's word it stops before doing anything
            r = subprocess.run(["bash", str(ws / "tools" / "publish_web.sh"), "edition 1: x"], capture_output=True, text=True,
                               env={**os.environ, "OWNER_WORD": ""})
            self.assertEqual(r.returncode, 2)
            self.assertIn("owner's word", r.stdout)
            # the copy of the generator renders the same site without the skill
            self.assertTrue((repo / "tools" / "readback-web" / "scripts" / "web" / "cli.py").is_file())
            self.assertTrue((repo / "tools" / "readback-web" / "assets" / "web" / "site.css").is_file())
            self.assertNotIn("private", json.loads((repo / "web.json").read_text(encoding="utf-8"))["web"])

    def test_screenshot_detection_does_not_fail(self):
        why = screenshot.available()
        self.assertTrue(why is None or isinstance(why, str))
        self.assertTrue((ROOT / "skills/readback/assets/web/cdp-shot.mjs").is_file())

    def test_example_config_is_valid(self):
        cfg = json.loads((ROOT / "examples" / "web-grh-compact.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as t:
            ws = make_workspace(Path(t))
            c = config.load(ws, ROOT / "examples" / "web-grh-compact.json")
            self.assertEqual(c["figure"]["recipe"], "zeta-critical-line")
            self.assertEqual(c["documents"][0]["file"], "catalogue-full.pdf")
            self.assertEqual(sorted(cfg), ["web"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
