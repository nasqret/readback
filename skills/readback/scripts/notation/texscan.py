"""TeX scanning for the notation graph: comments, groups, macro definitions and uses, environments, letters.

Standard library only. Offsets are into the comment-stripped text, which keeps every newline of the source, so a
line number computed from an offset is the line of the source file.
"""
from __future__ import annotations

import re
import unicodedata

# ----------------------------------------------------------------------------------------------- basic scanning

def strip_comments(s: str) -> str:
    """Remove TeX comments (an unescaped % to the end of the line); every newline is kept."""
    out = []
    for ln in s.split("\n"):
        i, cut = 0, None
        while i < len(ln):
            c = ln[i]
            if c == "\\":
                i += 2
                continue
            if c == "%":
                cut = i
                break
            i += 1
        out.append(ln if cut is None else ln[:cut])
    return "\n".join(out)


def comment_of(line: str) -> str:
    """The comment of one source line (text after an unescaped %), stripped."""
    i = 0
    while i < len(line):
        if line[i] == "\\":
            i += 2
            continue
        if line[i] == "%":
            return line[i + 1:].strip()
        i += 1
    return ""


def group_end(s: str, i: int) -> int:
    """Index of the brace closing the group opened at s[i] == '{'; -1 if none."""
    depth, j, n = 0, i, len(s)
    while j < n:
        c = s[j]
        if c == "\\":
            j += 2
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return j
        j += 1
    return -1


def bracket_end(s: str, i: int) -> int:
    """Index of the ']' closing an optional argument opened at s[i] == '['; braces nest."""
    depth, j, n = 0, i + 1, len(s)
    while j < n:
        c = s[j]
        if c == "\\":
            j += 2
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
        elif c == "]" and depth == 0:
            return j
        j += 1
    return -1


def skip_ws(s: str, j: int) -> int:
    n = len(s)
    while j < n and s[j] in " \t\n\r":
        j += 1
    return j


def read_groups(s: str, j: int, n: int) -> tuple[list[tuple[int, int]], int]:
    """Read up to n brace groups starting at j (white space between them allowed, as the signature gate reads
    them). Returns the spans (start, end) of the group contents and the index after the last group read."""
    spans = []
    while len(spans) < n:
        k = skip_ws(s, j)
        if k < len(s) and s[k] == "{":
            e = group_end(s, k)
            if e < 0:
                break
            spans.append((k + 1, e))
            j = e + 1
        else:
            break
    return spans, j


def line_index(s: str) -> list[int]:
    """Offsets at which lines start, for offset -> line number."""
    starts = [0]
    for m in re.finditer("\n", s):
        starts.append(m.end())
    return starts


def line_of(starts: list[int], off: int) -> int:
    import bisect
    return bisect.bisect_right(starts, off)


# ----------------------------------------------------------------------------------------------- macro definitions

DEF_RX = re.compile(r"\\(newcommand|renewcommand|providecommand|DeclareMathOperator|DeclareRobustCommand)\*?\s*"
                    r"(?:\{\s*\\([A-Za-z@]+)\s*\}|\\([A-Za-z@]+))")
DEFTEX_RX = re.compile(r"\\def\s*\\([A-Za-z@]+)((?:#\d)*)\s*\{")
INPUT_RX = re.compile(r"\\input\{([^}]+)\}")

LAYOUT = re.compile(r"\\(?:par|vspace|addvspace|noindent|fontsize|selectfont|color|textcolor|sffamily|ttfamily|"
                    r"bfseries|itshape|hspace|csname|hangindent|begingroup|endgroup|fcolorbox|parbox|llap|rlap|"
                    r"refstepcounter|label|phantomsection|Needspace|needspace|tikz|href|includegraphics|leanfont|"
                    r"addfontfeatures|raggedright|pagestyle|newpage|clearpage|item|section|subsection|"
                    r"includepdf|input|setlength|linewidth|baselineskip|leanquote|lean|statement|nt|cs|textbf|texttt|textsc|"
                    r"emph|mbox|url|hyperref|nameref|autoref|footnote|enspace|ignorespaces|unskip|nobreak|leanquoteline|leantag|"
                    r"leanline|fillin|crow|quoted|bx|subhead|head|sect|sep|legdot|fbox)(?![A-Za-z])")


def macro_defs(text: str, raw: str | None = None, origin: str = "", line0: int = 0) -> list[dict]:
    """Every macro definition in comment-stripped `text`, in order: name, number of arguments, optional default,
    body, the command used, the source line and the comment on that line of the raw source."""
    out = []
    raw_lines = raw.split("\n") if raw is not None else None
    starts = line_index(text)
    for m in DEF_RX.finditer(text):
        cmd, name = m.group(1), m.group(2) or m.group(3)
        j = m.end()
        nargs, default = 0, None
        k = skip_ws(text, j)
        if cmd == "DeclareMathOperator":
            if k < len(text) and text[k] == "{":
                e = group_end(text, k)
                body = text[k + 1:e]
                ln = line_of(starts, m.start())
                out.append({"name": name, "nargs": 0, "default": None, "body": r"\operatorname{%s}" % body,
                            "cmd": cmd, "line": ln + line0, "origin": origin,
                            "comment": comment_of(raw_lines[ln - 1]) if raw_lines and ln - 1 < len(raw_lines) else ""})
            continue
        if k < len(text) and text[k] == "[":
            e = bracket_end(text, k)
            try:
                nargs = int(text[k + 1:e].strip())
            except ValueError:
                nargs = 0
            k = skip_ws(text, e + 1)
            if k < len(text) and text[k] == "[":
                e2 = bracket_end(text, k)
                default = text[k + 1:e2]
                k = skip_ws(text, e2 + 1)
        if k < len(text) and text[k] == "{":
            e = group_end(text, k)
            if e < 0:
                continue
            body = text[k + 1:e]
        else:
            continue
        ln = line_of(starts, m.start())
        out.append({"name": name, "nargs": nargs, "default": default, "body": body, "cmd": cmd,
                    "line": ln + line0, "origin": origin,
                    "comment": comment_of(raw_lines[ln - 1]) if raw_lines and ln - 1 < len(raw_lines) else ""})
    for m in DEFTEX_RX.finditer(text):
        name, params = m.group(1), m.group(2)
        k = m.end() - 1
        e = group_end(text, k)
        if e < 0:
            continue
        ln = line_of(starts, m.start())
        out.append({"name": name, "nargs": len(params) // 2, "default": None, "body": text[k + 1:e], "cmd": "def",
                    "line": ln + line0, "origin": origin,
                    "comment": comment_of(raw_lines[ln - 1]) if raw_lines and ln - 1 < len(raw_lines) else ""})
    out.sort(key=lambda d: d["line"])
    return out


def is_layout(body: str) -> bool:
    return bool(LAYOUT.search(body))


CS_RX = re.compile(r"\\([A-Za-z]+)")


def invoked(body: str) -> list[str]:
    """Control sequences invoked in a TeX string, in order, without repetition."""
    seen, out = set(), []
    for m in CS_RX.finditer(body):
        n = m.group(1)
        if n not in seen:
            seen.add(n)
            out.append(n)
    return out


# ----------------------------------------------------------------------------------------------- environments

def environments(text: str, names: tuple) -> list[dict]:
    """\\begin{env}...\\end{env} for the given environment names, nesting respected. Each: env, start (offset of
    \\begin), body_start, end (offset after \\end{env}), opt (the optional argument, if any)."""
    rx = re.compile(r"\\(begin|end)\{(%s)\}" % "|".join(re.escape(n) for n in names))
    stack, out = [], []
    for m in rx.finditer(text):
        kind, env = m.group(1), m.group(2)
        if kind == "begin":
            j = m.end()
            opt = None
            k = skip_ws(text, j)
            if k < len(text) and text[k] == "[":
                e = bracket_end(text, k)
                if e > 0:
                    opt = text[k + 1:e]
                    j = e + 1
            stack.append({"env": env, "start": m.start(), "body_start": j, "opt": opt})
        else:
            for i in range(len(stack) - 1, -1, -1):
                if stack[i]["env"] == env:
                    b = stack.pop(i)
                    b["end"] = m.end()
                    b["body_end"] = m.start()
                    out.append(b)
                    break
    out.sort(key=lambda b: b["start"])
    return out


# ----------------------------------------------------------------------------------------------- symbols and letters

GREEK = ("alpha|beta|gamma|delta|epsilon|varepsilon|zeta|eta|theta|vartheta|iota|kappa|varkappa|lambda|mu|nu|xi|pi|"
         "varpi|rho|varrho|sigma|varsigma|tau|upsilon|phi|varphi|chi|psi|omega|Gamma|Delta|Theta|Lambda|Xi|Pi|Sigma|"
         "Upsilon|Phi|Psi|Omega|ell|imath|jmath|digamma|varGamma|varDelta|varTheta|varLambda|varXi|varPi|varSigma|"
         "varPhi|varPsi|varOmega|aleph|hbar|partial|nabla|wp|Bbbk")
STYLES = ("mathfrak", "mathcal", "mathscr", "mathsf", "mathbb", "mathrm", "mathbf", "mathit", "mathtt", "boldsymbol",
          "bm", "symbf", "symsf", "symcal", "symfrak", "symscr", "symbb", "symrm", "textsf", "textrm", "mathsfit",
          "operatorname", "text", "textup", "mathup")
ACCENTS = ("hat", "widehat", "tilde", "widetilde", "bar", "overline", "check", "dot", "ddot", "vec", "breve", "acute",
           "grave", "underline", "mathring", "overrightarrow")
STYLE_CANON = {"symbf": "mathbf", "bm": "mathbf", "boldsymbol": "mathbf", "symsf": "mathsf", "symcal": "mathcal",
               "symfrak": "mathfrak", "symscr": "mathscr", "symbb": "mathbb", "symrm": "mathrm", "textsf": "mathsf",
               "textrm": "mathrm", "textup": "mathrm", "mathup": "mathrm", "operatorname": "mathrm", "text": "mathrm",
               "mathit": "", "widehat": "hat", "widetilde": "tilde", "overline": "bar"}

UNI_GREEK = {}
for _n in GREEK.split("|"):
    pass


def _uni_to_tex_char(ch: str) -> str:
    """One Unicode character as TeX (math letters, Greek, sub- and superscripts, primes)."""
    if ch.isascii():
        return ch
    special = {"ℓ": r"\ell", "ȷ": r"\jmath", "ı": r"\imath", "∂": r"\partial", "′": "'", "″": "''", "‴": "'''",
               "ϑ": r"\vartheta", "ϖ": r"\varpi", "ϱ": r"\varrho", "ϰ": r"\varkappa", "ς": r"\varsigma",
               "ϕ": r"\phi", "φ": r"\varphi", "ϵ": r"\epsilon", "ε": r"\varepsilon", "ℰ": r"\mathcal{E}",
               "ℒ": r"\mathcal{L}", "ℋ": r"\mathcal{H}", "ℐ": r"\mathcal{I}", "ℛ": r"\mathcal{R}", "ℬ": r"\mathcal{B}",
               "ℱ": r"\mathcal{F}", "ℳ": r"\mathcal{M}", "ℯ": "e", "ℊ": "g", "ℴ": "o", "ℭ": r"\mathfrak{C}",
               "ℌ": r"\mathfrak{H}", "ℑ": r"\mathfrak{I}", "ℜ": r"\mathfrak{R}", "ℨ": r"\mathfrak{Z}", "ℂ": r"\mathbb{C}",
               "ℕ": r"\mathbb{N}", "ℚ": r"\mathbb{Q}", "ℝ": r"\mathbb{R}", "ℤ": r"\mathbb{Z}", "ℙ": r"\mathbb{P}",
               "ℍ": r"\mathbb{H}", "°": r"^{\circ}", "∗": "*", "⁺": "^{+}", "⁻": "^{-}", "̃": "", "̂": "", "̄": "",
               "√": r"\sqrt", "#": r"\#", "∞": r"\infty"}
    if ch in special:
        return special[ch]
    try:
        name = unicodedata.name(ch)
    except ValueError:
        return ch
    dec = unicodedata.decomposition(ch).split()
    if dec and dec[0] in ("<sub>", "<super>"):
        base = chr(int(dec[-1], 16))
        return ("_" if dec[0] == "<sub>" else "^") + _uni_to_tex_char(base)
    m = re.match(r"(?:MATHEMATICAL )?((?:BOLD |ITALIC |SANS-SERIF |SCRIPT |FRAKTUR |DOUBLE-STRUCK |MONOSPACE |BOLD-)*)"
                 r"(GREEK )?(SMALL|CAPITAL) (?:LETTER )?(\w+)( SYMBOL)?$", name)
    if m:
        style, greek, case, letter, symbol = m.groups()
        style = style.replace("-", " ").split()
        if greek or name.startswith("GREEK"):
            g = letter.lower()
            g = {"lamda": "lambda", "final sigma": "varsigma"}.get(g, g)
            if symbol:
                g = "var" + g
            base = "\\" + (g.capitalize() if case == "CAPITAL" else g)
        else:
            base = letter.upper() if case == "CAPITAL" else letter.lower()
            if len(letter) != 1:
                return ch
        st = ""
        if "FRAKTUR" in style:
            st = "mathfrak"
        elif "SCRIPT" in style:
            st = "mathcal"
        elif "DOUBLE" in style or "STRUCK" in style:
            st = "mathbb"
        elif "SANS" in style:
            st = "mathsf"
        elif "MONOSPACE" in style:
            st = "mathtt"
        elif "BOLD" in style:
            st = "mathbf"
        return "\\%s{%s}" % (st, base) if st else base
    if name.startswith("GREEK"):
        return ch
    return ch


def uni_to_tex(s: str) -> str:
    """A symbol written in Unicode (MEMORY.md, Lean names) as TeX, e.g. 'N₀' -> 'N_0', '𝔷_D' -> '\\mathfrak{z}_D'."""
    out = []
    for ch in unicodedata.normalize("NFC", s):
        if unicodedata.combining(ch):
            acc = {"̃": r"\tilde", "̂": r"\hat", "̄": r"\bar", "̌": r"\check", "̇": r"\dot"}.get(ch)
            if acc and out:
                out[-1] = "%s{%s}" % (acc, out[-1])
            continue
        out.append(_uni_to_tex_char(ch))
    t = "".join(out)
    t = re.sub(r"(_[0-9a-z])(_[0-9a-z])+", lambda m: "_{" + m.group(0).replace("_", "") + "}", t)
    t = re.sub(r"_([A-Za-z]{2,})(?![A-Za-z{])", r"_{\\mathrm{\1}}", t)      # A_max -> A_{\mathrm{max}}
    t = re.sub(r"(?<=[A-Za-z0-9}])\*", "^*", t)
    return t


def canon(tex: str, zero_ary: dict | None = None, depth: int = 0) -> str:
    """A canonical key for a short symbol: 0-ary macros expanded (zero_ary: name -> body), spacing dropped,
    braces around one token dropped, \\operatorname/\\text unified with \\mathrm, primes unified."""
    s = tex.strip()
    if zero_ary and depth < 6:
        def rep(m):
            n = m.group(1)
            b = zero_ary.get(n)
            return "{%s}" % b if b is not None else m.group(0)
        s2 = re.sub(r"\\([A-Za-z]+)(?![A-Za-z])", rep, s)
        if s2 != s:
            return canon(s2, zero_ary, depth + 1)
    s = s.replace("$", "")
    s = re.sub(r"\\(?:[,;:! ]|quad|qquad|left|right|big|Big|bigl|bigr|Bigl|Bigr|displaystyle|textstyle|limits|nolimits|allowbreak|m)(?![A-Za-z])", "", s)
    s = s.replace("~", "")
    s = re.sub(r"\\(symbf|bm|boldsymbol|symsf|symcal|symfrak|symscr|symbb|symrm|textsf|textrm|textup|mathup|operatorname|text|mathit|widehat|widetilde|overline)(?![A-Za-z])",
               lambda m: "\\" + STYLE_CANON.get(m.group(1), m.group(1)) if STYLE_CANON.get(m.group(1), m.group(1)) else "", s)
    s = s.replace(r"^{\prime}", "'").replace(r"^\prime", "'").replace(r"\prime", "'").replace("′", "'")
    s = s.replace(r"^{\prime\prime}", "''")
    s = re.sub(r"\s+", "", s)
    # braces around a single token: {x} -> x (but keep the argument braces of a style or accent)
    for _ in range(4):
        s2 = re.sub(r"(?<![A-Za-z])\{(\\[A-Za-z]+|[^{}\\])\}", r"\1", s)
        s2 = re.sub(r"\\(mathfrak|mathcal|mathscr|mathsf|mathbb|mathrm|mathbf|mathtt|hat|tilde|bar|check|dot|ddot|vec|breve|underline|mathring)(\\[A-Za-z]+|[A-Za-z0-9])",
                    r"\\\1{\2}", s2)
        if s2 == s:
            break
        s = s2
    for _ in range(4):                       # {\mathfrak{s}} -> \mathfrak{s}; an outer group around everything
        s2 = re.sub(r"(?<![A-Za-z_^])\{(\\[A-Za-z]+\{[^{}]*\})\}", r"\1", s)
        if s2.startswith("{") and group_end(s2, 0) == len(s2) - 1:
            s2 = s2[1:-1]
        if s2 == s:
            break
        s = s2
    s = re.sub(r"_\{([^{}])\}", r"_\1", s)
    s = re.sub(r"\^\{([^{}])\}", r"^\1", s)
    s = re.sub(r"\^\{(''?'?)\}", r"\1", s)
    return s


LETTER_RX = re.compile(
    r"^(?:\\(?:%s)\{)*" % "|".join(("mathfrak", "mathcal", "mathscr", "mathsf", "mathbb", "mathrm", "mathbf", "mathtt",
                                    "hat", "tilde", "bar", "check", "dot", "ddot", "vec", "breve", "underline", "mathring"))
    + r"(?:[A-Za-z]|\\(?:%s))\}*" % GREEK
    + r"(?:'{1,3})?"
    + r"(?:(?:_(?:[A-Za-z0-9*]|\\[A-Za-z]+(?:\{[^{}]{1,8}\})?|\{(?:[^{}]|\{[^{}]*\}){1,30}\})|\^(?:[A-Za-z0-9*+\-]|\\[A-Za-z]+(?:\{[^{}]{1,8}\})?|\{(?:[^{}]|\{[^{}]*\}){1,30}\}))){0,2}"
    + r"(?:'{1,3})?$")


def letter_like(c: str) -> bool:
    """Is a canonical symbol a letter (one letter with style, accent, primes, a short sub- or superscript)?"""
    if not c or len(c) > 60:
        return False
    return bool(LETTER_RX.match(c))


def base_letter(c: str) -> str:
    """The letter of a canonical symbol without sub- and superscripts and primes: 'x_1' -> 'x', '\\tau''' -> '\\tau'."""
    s = c
    m = re.match(r"^((?:\\[A-Za-z]+\{)*(?:[A-Za-z]+|\\[A-Za-z]+)\}*)", s) if s.startswith("\\") else re.match(r"^([A-Za-z])", s)
    return m.group(1) if m else s


def math_spans(text: str) -> list[tuple[int, int]]:
    """Spans of inline and display math in a text: $...$, \\(...\\), \\[...\\], and the math environments."""
    spans = []
    i, n = 0, len(text)
    rx = re.compile(r"\\\[|\\\(|\$\$|\$|\\begin\{(equation\*?|align\*?|gather\*?|multline\*?|aligned|gathered|cases|"
                    r"displaymath|eqnarray\*?)\}")
    while i < n:
        m = rx.search(text, i)
        if not m:
            break
        tok = m.group(0)
        if m.start() > 0 and text[m.start() - 1] == "\\" and tok.startswith("$"):
            i = m.end()
            continue
        if tok == "$":
            j = m.end()
            while j < n:
                if text[j] == "\\":
                    j += 2
                    continue
                if text[j] == "$":
                    break
                j += 1
            spans.append((m.end(), j))
            i = j + 1
        elif tok == "$$":
            j = text.find("$$", m.end())
            j = n if j < 0 else j
            spans.append((m.end(), j))
            i = j + 2
        elif tok in ("\\[", "\\("):
            close = "\\]" if tok == "\\[" else "\\)"
            j = text.find(close, m.end())
            j = n if j < 0 else j
            spans.append((m.end(), j))
            i = j + 2
        else:
            env = m.group(1)
            e = text.find("\\end{%s}" % env, m.end())
            e = n if e < 0 else e
            spans.append((m.end(), e))
            i = e + len("\\end{%s}" % env)
    return spans


def split_top(s: str, seps: str = ",;") -> list[str]:
    """Split at separators outside braces, brackets and parentheses."""
    out, depth, cur, i = [], 0, [], 0
    while i < len(s):
        c = s[i]
        if c == "\\":
            m = re.match(r"\\(langle|rangle|lbrace|rbrace|lvert|rvert|lVert|rVert|\{|\}|[A-Za-z]+|.)", s[i:])
            tok = m.group(0) if m else s[i:i + 2]
            if tok in ("\\langle", "\\lbrace", "\\{", "\\lvert", "\\lVert"):
                depth += 1
            elif tok in ("\\rangle", "\\rbrace", "\\}", "\\rvert", "\\rVert"):
                depth -= 1
            cur.append(tok)
            i += len(tok)
            continue
        if c in "{[(":
            depth += 1
        elif c in "}])":
            depth -= 1
        if c in seps and depth <= 0:
            out.append("".join(cur))
            cur = []
        else:
            cur.append(c)
        i += 1
    out.append("".join(cur))
    return [x for x in (y.strip() for y in out) if x]


def detex(s: str) -> str:
    """Plain words from a TeX fragment (for meanings): math kept as $...$, references dropped."""
    s = re.sub(r"\\(?:ref|eqref|cref|label|cite)\{[^}]*\}", "", s)
    s = re.sub(r"\\(?:emph|textbf|textit|textup|text|kw|mbox)\{", "{", s)
    s = re.sub(r"\\m\{", "{", s)
    s = s.replace("~", " ").replace("\\,", " ").replace("\\ ", " ")
    s = re.sub(r"\s+", " ", s)
    return s.strip()
