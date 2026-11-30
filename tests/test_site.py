"""The reading site, its optional parts and the overlay tools, on the tiny example (no LaTeX needed: the note is prebuilt).

    python3 tests/test_site.py

Covers: declarations.json (always written, schema readback/declarations/1), chapters from book_outline, the optional typeset
overlay (absent, accepted, rejected, in another folder), the optional stamp.json, the lede setting, vendored assets and no
request to another host, 0 broken links, `claims_overlay.py` check / lint / polish, and `rb.py mail send --payload` with several files.
"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills/readback/scripts"
ASSETS = ROOT / "skills/readback/assets/site"
SAMPLE = ROOT / "examples/tiny-sample"
sys.path.insert(0, str(SCRIPTS))


def run(ws, *args, expect=0, script="rb.py"):
    r = subprocess.run([sys.executable, "-B", str(SCRIPTS / script), *args], cwd=ws, capture_output=True, text=True, timeout=300)
    assert r.returncode == expect, f"{script} {' '.join(args)}: exit {r.returncode}\n{r.stdout[-800:]}{r.stderr[-800:]}"
    return r


class SiteCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.tmp = Path(cls.folder.name)
        cls.ws = cls.tmp / "ws"
        art = cls.tmp / "artifact"
        shutil.copytree(ROOT / "examples/tiny-lean", art, ignore=shutil.ignore_patterns(".lake", "lake-manifest.json"))
        run(cls.tmp, "init", str(cls.ws), "--artifact", str(art), "--root", "Tiny.Main", "--name", "Tiny sums")
        shutil.copytree(SAMPLE / "units/3", cls.ws / "reading/units/3")
        shutil.copytree(SAMPLE / "notes/gauss", cls.ws / "notes/gauss")
        run(cls.ws, "check", "3")
        run(cls.ws, "status")
        cls.cfg0 = (cls.ws / "readback.json").read_text(encoding="utf-8")

    def tearDown(self):
        (self.ws / "readback.json").write_text(self.cfg0, encoding="utf-8")
        for p in ("stamp.json", "typeset", "book/site"):
            q = self.ws / p
            shutil.rmtree(q) if q.is_dir() else q.unlink(missing_ok=True)

    def configure(self, **site):
        cfg = json.loads(self.cfg0)
        cfg.update(site.pop("top", {}))
        if site:
            cfg["site"] = site
        (self.ws / "readback.json").write_text(json.dumps(cfg), encoding="utf-8")

    def build(self, name="out"):
        out = self.tmp / name
        r = run(self.ws, "site", "--out", str(out))
        return out, json.loads((out / "site.json").read_text(encoding="utf-8"))["counts"], r.stdout

    def overlay(self, where="book/site/claims-tex", **change):
        proof = "two_mul_sumTo_id.json"
        doc = {"schema": "readback/claims-tex/1", "unit": "3",
               "proofs": {proof: {"summary": "Induction on $n$.", "steps": {"1": "Induction on $n$."}}},
               "members": {"Tiny.Gauss:13:9": "For every natural number $n$: $2\\cdot(0+1+\\dots+n)=n(n+1)$."}}
        doc.update(change)
        d = self.ws / where
        d.mkdir(parents=True, exist_ok=True)
        (d / "3.json").write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        return d / "3.json"


class SiteTests(SiteCase):
    def test_declarations_json_and_links(self):
        out, c, said = self.build()
        d = json.loads((out / "declarations.json").read_text(encoding="utf-8"))
        self.assertEqual(d["schema"], "readback/declarations/1")
        self.assertEqual(c["declarations_indexed"]["declarations"], len(d["declarations"]))
        self.assertEqual(c["declarations_indexed"]["with_proof"], 2)
        row = next(x for x in d["declarations"] if x["id"] == "Tiny.Gauss:13:9")
        for key in ("id", "name", "kind", "module", "line", "unit", "chapter", "source", "unit_page", "proof", "notes"):
            self.assertIn(key, row)
        for x in [row["source"], row["proof"], *(n["href"] for n in row["notes"])]:
            if x:
                self.assertTrue((out / x.split("#")[0]).is_file(), x)
        self.assertEqual(c["links"]["broken"], 0, c["links"])
        self.assertIn("0 broken", said)
        r = run(self.ws, "site", "--out", str(out))                     # a site made by this command is replaced
        self.assertEqual(r.returncode, 0)

    def test_assets_are_vendored_and_no_page_asks_another_host(self):
        out, c, _ = self.build()
        for f in ("katex/katex.min.js", "katex/katex.min.css", "pdfjs/pdf.min.mjs", "pdfjs/pdf.worker.min.mjs", "fonts/NewCM10-Book.otf", "NOTICE.txt"):
            self.assertTrue((out / "assets/vendor" / f).is_file(), f)
        for f in [*out.glob("*.html"), *out.glob("assets/*.css")]:
            self.assertFalse(re.search(r'(?:src|href)="(?:https?:)?//(?!github\.com)', f.read_text(encoding="utf-8")), f.name)
        self.assertTrue(list((out / "assets/vendor/katex/fonts").glob("*.woff2")))

    def test_note_page_has_data_for_reading_mode(self):
        out, c, _ = self.build()
        html = (out / "note-gauss.html").read_text(encoding="utf-8")
        data = json.loads(re.search(r'<script type="application/json" id="note-data">(.*?)</script>', html, re.S).group(1))
        self.assertEqual(data["note"], "gauss")
        self.assertEqual(len(html.split('<article class="decl"')) - 1, len(data["decls"]))
        self.assertTrue((out / data["pdf"]).is_file())
        self.assertIn('id="stamp"', html)

    def test_chapters_come_from_book_outline(self):
        out, c, _ = self.build("plain")
        self.assertEqual(c["chapter_pages"], 1)                            # no "book": one chapter per unit with notes
        self.configure(top={"book": {"title": "T", "chapters": [{"numeral": "I", "title": "Sums, by induction", "units": ["3"]},
                                                                  {"numeral": "II", "title": "Nothing here", "units": ["1"]}]}})
        out, c, _ = self.build("book")
        self.assertEqual(c["chapter_pages"], 2)
        self.assertIn("Sums, by induction", (out / "chapter-1.html").read_text(encoding="utf-8"))
        self.assertIn("Chapter II", (out / "index.html").read_text(encoding="utf-8"))
        d = json.loads((out / "declarations.json").read_text(encoding="utf-8"))
        self.assertEqual([x["numeral"] for x in d["chapters"]], ["I", "II"])
        self.assertEqual(next(x for x in d["declarations"] if x["id"] == "Tiny.Gauss:13:9")["chapter"], "I")

    def test_lede_setting(self):
        out, _, _ = self.build()
        self.assertIn("is what this site reads", (out / "index.html").read_text(encoding="utf-8"))
        self.configure(lede="is a tiny artifact")
        out, _, _ = self.build()
        self.assertIn("is a tiny artifact", (out / "index.html").read_text(encoding="utf-8"))

    def test_stamp_is_optional(self):
        out, c, _ = self.build()
        self.assertFalse((out / "stamp.json").exists() or c["stamp"])
        (self.ws / "stamp.json").write_text(json.dumps({"edition": 3, "date": "2026-11-30", "commit": "abcdef0123"}), encoding="utf-8")
        out, c, _ = self.build("stamped")
        self.assertEqual(json.loads((out / "stamp.json").read_text(encoding="utf-8"))["edition"], 3)
        self.assertTrue(c["stamp"])
        (self.ws / "stamp.json").write_text("{\"nonsense\": 1}", encoding="utf-8")
        out, c, said = self.build("badstamp")
        self.assertFalse((out / "stamp.json").exists())
        self.assertIn("no stamp", said)
        self.configure(stamp="typeset-stamp.json")                          # a path named in readback.json
        (self.ws / "typeset-stamp.json").write_text(json.dumps({"edition": "7"}), encoding="utf-8")
        out, c, _ = self.build("named")
        (self.ws / "typeset-stamp.json").unlink()
        self.assertEqual(json.loads((out / "stamp.json").read_text(encoding="utf-8"))["edition"], "7")


class OverlayTests(SiteCase):
    def test_without_overlay_the_plain_text_is_shown(self):
        out, c, _ = self.build()
        self.assertEqual((c["overlay"]["units"], c["overlay"].get("typeset", 0)), (0, 0))
        self.assertNotIn('<span class="m">', (out / "unit-3.html").read_text(encoding="utf-8"))
        self.assertIn("no typeset overlay", (out / "about.html").read_text(encoding="utf-8"))

    def test_an_entry_is_typeset_only_when_it_keeps_the_words(self):
        self.overlay()
        out, c, said = self.build()
        self.assertEqual(c["overlay"]["units"], 1)
        self.assertGreaterEqual(c["overlay"]["typeset"], 2)
        self.assertIn('<span class="m">2\\cdot(0+1+\\dots+n)=n(n+1)</span>', (out / "unit-3.html").read_text(encoding="utf-8"))
        self.assertIn("texts typeset from the overlay", said)
        self.overlay(members={"Tiny.Gauss:13:9": "For $n$: $2n$."})            # words of the original are lost
        out, c, _ = self.build("rejected")
        self.assertGreaterEqual(c["overlay"].get("rejected", 0), 1)
        self.assertNotIn("$2n$", (out / "unit-3.html").read_text(encoding="utf-8"))

    def test_the_overlay_folder_is_configurable(self):
        self.overlay(where="typeset")
        out, c, _ = self.build("default")
        self.assertEqual(c["overlay"]["units"], 0)
        self.configure(overlay="typeset")
        out, c, _ = self.build("named")
        self.assertEqual(c["overlay"]["units"], 1)

    def test_claims_overlay_check_lint_polish(self):
        r = run(self.ws, "check", script="claims_overlay.py")
        self.assertIn("no overlay files", r.stdout)
        path = self.overlay(proofs={"two_mul_sumTo_id.json": {"summary": "Proof $n <= 3$.", "steps": {"1": "Induction on $n$."}}})
        r = run(self.ws, "check", expect=1, script="claims_overlay.py")        # steps and members are missing; words are lost
        self.assertIn("missing", r.stdout)
        self.assertIn("words lost", r.stdout)
        r = run(self.ws, "lint", script="claims_overlay.py")
        self.assertIn("ASCII operator in math", r.stdout)
        run(self.ws, "polish", "--dry", script="claims_overlay.py")
        self.assertIn("<=", path.read_text(encoding="utf-8"))
        run(self.ws, "polish", script="claims_overlay.py")
        text = json.loads(path.read_text(encoding="utf-8"))["proofs"]["two_mul_sumTo_id.json"]["summary"]
        self.assertIn("\\le", text)
        self.assertNotIn("<=", text)
        r = run(self.ws, "check", "99", expect=1, script="claims_overlay.py")
        self.assertIn("no overlay", r.stdout)

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_katex_check_finds_a_formula_that_does_not_render(self):
        self.overlay(members={"Tiny.Gauss:13:9": "For every natural number $n$: $\\frac{$ n(n+1)."})
        r = run(self.ws, "check", "3", expect=1, script="claims_overlay.py")
        self.assertIn("KaTeX", r.stdout)


class MailPayload(SiteCase):
    def test_every_payload_file_is_attached(self):
        files = []
        for n in ("a.txt", "b.txt", "c.txt", "d.txt"):
            f = self.tmp / n
            f.write_text(n, encoding="utf-8")
            files.append(str(f))
        body = self.tmp / "body.md"
        body.write_text("Four files.\n", encoding="utf-8")
        common = ["mail", "--as", "astra", "send", "--type", "result", "--slug", "files", "--subject", "Files", "--body", str(body)]
        r = run(self.ws, *common, "--payload", files[0], files[1], "--payload", files[2], "--payload", files[3])
        sent = Path(re.search(r"sent (\S+)", r.stdout).group(1))
        self.assertEqual(sorted(p.name for p in sent.iterdir() if p.name != "MESSAGE.md"), ["a.txt", "b.txt", "c.txt", "d.txt"])
        r = run(self.ws, *common[:6], "--slug", "same", "--subject", "x", "--body", str(body), "--payload", files[0], "--payload", files[0], expect=1)
        self.assertIn("share a name", r.stderr)


if __name__ == "__main__":
    unittest.main()
