"""Occurrences of a letter in the TeX of a note (math mode, macro bodies not expanded): an upper bound for the places
where a rename of one of its meanings has to be looked at (both meanings are counted: the TeX does not say which is which)."""
import re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common import *
import texscan

_cache = {}

def math_text(note):
    if note in _cache:
        return _cache[note]
    p = ROOT / DOC[note]["tex"]
    raw = p.read_text(encoding="utf-8", errors="replace")
    t = texscan.strip_comments(raw)
    i = t.find("\\begin{document}")
    if i >= 0:
        t = t[i:]
    spans = texscan.math_spans(t)
    segs = [t[a:b] for a, b in spans]
    txt = "\n".join(segs)
    # drop word-like arguments
    for cmd in ("text", "mathrm", "operatorname", "textbf", "textit", "emph", "code", "mbox", "label", "ref", "eqref", "cite", "textrm", "operatorname*", "mathbbm"):
        txt = re.sub(r"\\" + re.escape(cmd) + r"\s*\{[^{}]*\}", " ", txt)
    _cache[note] = txt
    return txt

STY = {"bf": "mathbf", "sf": "mathsf", "fr": "mathfrak", "cal": "mathcal", "bb": "mathbb", "bs": "boldsymbol", "rm": "mathrm", "it": "mathit"}

def count_token(note, glyph):
    txt = math_text(note)
    st, base, dec = split_glyph(glyph)
    if st != "pl":
        pat = r"\\" + STY[st] + r"\s*\{\s*" + re.escape(base) + r"\s*\}"
        return len(re.findall(pat, txt))
    # plain: remove styled glyphs and commands that are not the target
    t = re.sub(r"\\(mathbf|mathsf|mathfrak|mathcal|mathbb|boldsymbol|mathit|mathrm|mathtt)\s*\{[^{}]*\}", " ", txt)
    if base.startswith("\\"):
        return len(re.findall(re.escape(base) + r"(?![A-Za-z])", t))
    t = re.sub(r"\\[A-Za-z]+", " ", t)
    t = re.sub(r"\\.", " ", t)
    if dec.startswith("'"):
        return len(re.findall(r"(?<![A-Za-z])" + re.escape(base) + r"'", t))
    return len(re.findall(r"(?<![A-Za-z])" + re.escape(base) + r"(?![A-Za-z])", t))

def split_old(old):
    """a rename's old field may list several glyphs: 'N, N_a', 'u, v, v\', v^*', 'K(S), K_g(S)'."""
    parts = re.split(r",\s*(?![^{}]*\})", old)
    out = []
    for p in parts:
        p = re.sub(r"\(.*?\)", "", p).strip()
        if p:
            out.append(p)
    return out

def count_old(note, old):
    n = 0
    for g in split_old(old):
        try:
            n += count_token(note, g)
        except Exception:
            pass
    return n

if __name__ == "__main__":
    for note, g in [("cm-field", "f"), ("one-sided-bound", "w"), ("seesaw-identity", r"\mathsf{N}"), ("admissible-data", r"\tau"), ("admissible-data", "m'")]:
        print(note, g, count_token(note, g))
