"""Figures for the hero of the home page, generated to suit the work. Pure Python (SVG written by hand, complex
numerics with cmath); no numpy, no matplotlib.

Recipes, chosen with web.figure.recipe:
  "constellation"        the default: the units of the workspace as a constellation. One point for a unit, sized by
                         its members, coloured by its chapter, dimmed while it has no note; a line for each
                         dependence between units. Computed from reading/ledger/units.json (or the proposal) and the
                         book outline; the layout is a seeded force-directed layout, so it is the same every time.
  "zeta-critical-line"   t -> zeta(1/2 + it) in the complex plane, Euler-Maclaurin; passes through the origin at each
                         zero on the critical line. Facts: t_max, the zeros found, and the checks that were made.
  "none"                 no figure.
  a path                 the user's own SVG (relative to the workspace, the repository or the configuration file).

Each recipe returns (svg, facts, caption). The facts are written next to the figure (assets/figures/hero.json) and the
caption is made from them, so that no number of the caption is typed.
"""
from __future__ import annotations

import cmath
import colorsys
import hashlib
import math
import random
import re
from fractions import Fraction
from pathlib import Path

import book_outline

from .util import esc, jload

W, H = 1400, 600


def _f(x: float) -> str:
    s = f"{x:.2f}".rstrip("0").rstrip(".")
    return s if s not in ("", "-0") else "0"


def _svg(title: str, desc: str, body: str) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" '
            f'aria-labelledby="t d"><title id="t">{esc(title)}</title><desc id="d">{esc(desc)}</desc>{body}</svg>\n')


# ------------------------------------------------------------------------------------------------ the constellation
def load_units(ws: Path):
    """([(id, title, members, [imports])], source file) from the reader's ledger or, failing that, the proposal."""
    for rel in ("reading/ledger/units.json", "reading/units.proposal.json"):
        d = jload(Path(ws) / rel)
        if isinstance(d, dict) and d.get("units"):
            return [(str(u["id"]), str(u.get("title") or ""), len(u.get("members") or []),
                     [str(i) for i in u.get("imports") or []]) for u in d["units"]], rel
    return [], None


def palette(n: int) -> list:
    """n colours for dark ground, spread by the golden angle."""
    out = []
    for i in range(n):
        r, g, b = colorsys.hls_to_rgb((0.62 + i * 0.381966) % 1.0, 0.68, 0.78)
        out.append("#%02x%02x%02x" % (round(r * 255), round(g * 255), round(b * 255)))
    return out


def layout(ids, edges, group, seed: int, iterations=None) -> dict:
    """Fruchterman-Reingold with a weak pull towards the centre of each group; returns {id: (x, y)} in [0, 1]^2.
    Deterministic: the start is drawn from random.Random(seed)."""
    n = len(ids)
    rnd = random.Random(seed)
    pos = {i: [rnd.random(), rnd.random()] for i in ids}
    if n <= 1:
        return {i: (0.5, 0.5) for i in ids}
    k = math.sqrt(1.0 / n)
    iters = iterations or max(40, min(300, int(6e6 / (n * n))))
    idx = {i: j for j, i in enumerate(ids)}
    xs = [pos[i][0] for i in ids]
    ys = [pos[i][1] for i in ids]
    members = {}
    for j, i in enumerate(ids):
        members.setdefault(group.get(i), []).append(j)
    pairs = [(idx[a], idx[b]) for a, b in edges if a in idx and b in idx and a != b]
    pull = min(1.0, 3.0 * n / max(len(pairs), 1))                  # a dense graph is pulled less, or it collapses
    for it in range(iters):
        t = 0.1 * (1 - it / iters) + 0.002
        dx = [0.0] * n
        dy = [0.0] * n
        for a in range(n):
            xa, ya = xs[a], ys[a]
            for b in range(a + 1, n):
                ex, ey = xa - xs[b], ya - ys[b]
                d2 = ex * ex + ey * ey + 1e-6
                f = k * k / d2
                dx[a] += ex * f
                dy[a] += ey * f
                dx[b] -= ex * f
                dy[b] -= ey * f
        for a, b in pairs:
            ex, ey = xs[a] - xs[b], ys[a] - ys[b]
            d = math.sqrt(ex * ex + ey * ey) + 1e-9
            f = d * pull
            dx[a] -= ex / d * f
            dy[a] -= ey / d * f
            dx[b] += ex / d * f
            dy[b] += ey / d * f
        for g, js in members.items():
            if g is None or len(js) < 2:
                continue
            cx = sum(xs[j] for j in js) / len(js)
            cy = sum(ys[j] for j in js) / len(js)
            for j in js:
                dx[j] += (cx - xs[j]) * 0.6 * k
                dy[j] += (cy - ys[j]) * 0.6 * k
        for j in range(n):
            dx[j] += (0.5 - xs[j]) * 0.15 * k             # a wide field: the picture is wider than high
            dy[j] += (0.5 - ys[j]) * 1.6 * k
            d = math.sqrt(dx[j] ** 2 + dy[j] ** 2) + 1e-12
            m = min(d, t)
            xs[j] += dx[j] / d * m
            ys[j] += dy[j] / d * m
    def fit(v):                  # 3rd to 97th percentile onto [0.05, 0.95]; the few points beyond are pulled to the border
        s_ = sorted(v)
        lo, hi = s_[int(0.03 * (n - 1))], s_[int(round(0.97 * (n - 1)))]
        span = (hi - lo) or 1.0
        return [min(1.0, max(0.0, 0.05 + 0.9 * (x - lo) / span)) for x in v]
    fx, fy = fit(xs), fit(ys)
    return {i: (fx[j], fy[j]) for j, i in enumerate(ids)}


def constellation(ws: Path, cfg: dict):
    """(svg, facts, caption) of the constellation of the units of a workspace."""
    units, source = load_units(ws)
    if not units:
        raise ValueError("no units to draw: the workspace has neither reading/ledger/units.json nor a unit proposal")
    out = book_outline.outline(ws)
    unit_chapter = out["unit_chapter"]
    chapters = [c for c in out["chapters"]]
    numerals = [c["numeral"] for c in chapters]
    cols = palette(len(numerals))
    colour_of = {num: cols[i] for i, num in enumerate(numerals)}
    has_note = set(book_outline.notes_by_unit(ws))
    ids = [u[0] for u in units]
    edges = sorted({(u[0], v) for u in units for v in u[3] if v in set(ids)})
    members = {u[0]: u[2] for u in units}
    seed = int(hashlib.sha256(("|".join(ids) + str(len(edges))).encode()).hexdigest()[:12], 16)
    pos = layout(ids, edges, {i: unit_chapter.get(i) for i in ids}, seed)
    mx = max(members.values()) or 1
    margin = 36
    px = lambda i: margin + pos[i][0] * (W - 2 * margin)          # noqa: E731
    py = lambda i: margin + pos[i][1] * (H - 2 * margin)          # noqa: E731
    rnd = random.Random(seed ^ 0x5EED)
    parts = []
    stars = 90
    for _ in range(stars):                                          # background stars: decoration, not data
        parts.append(f'<circle cx="{_f(rnd.random() * W)}" cy="{_f(rnd.random() * H)}" r="{_f(0.5 + rnd.random() * 0.8)}" '
                     f'fill="#e2e8f0" opacity="{_f(0.15 + rnd.random() * 0.35)}"/>')
    eo = 0.2 if len(edges) < 150 else 0.12
    lines = "".join(f"M{_f(px(a))},{_f(py(a))}L{_f(px(b))},{_f(py(b))}" for a, b in edges)
    if lines:
        parts.append(f'<path d="{lines}" fill="none" stroke="#94a3b8" stroke-width="0.7" opacity="{eo}"/>')
    order = sorted(ids, key=lambda i: members[i], reverse=True)       # large points first, small ones on top
    for i in order:
        col = colour_of.get(unit_chapter.get(i), "#64748b")
        r = 2.6 + 11.0 * math.sqrt(members[i] / mx)
        op = 0.95 if i in has_note else 0.42
        parts.append(f'<circle cx="{_f(px(i))}" cy="{_f(py(i))}" r="{_f(r * 2.3)}" fill="{col}" opacity="{_f(op * 0.16)}"/>')
        parts.append(f'<circle cx="{_f(px(i))}" cy="{_f(py(i))}" r="{_f(r)}" fill="{col}" opacity="{_f(op)}"/>')
    n_chap = len([c for c in chapters if c["units"]])
    desc = (f"A constellation of {len(ids)} units of the artifact: each point is a unit, sized by its number of members "
            f"and coloured by its chapter; {len(edges)} lines join a unit to the units it imports.")
    facts = {"recipe": "constellation", "units": len(ids), "edges": len(edges), "chapters": n_chap,
             "units_with_note": len([i for i in ids if i in has_note]), "members_total": sum(members.values()),
             "largest_unit_members": mx, "source": source, "outline_source": out["source"], "seed": seed,
             "layout": f"Fruchterman-Reingold, seeded, {max(40, min(300, int(6e6 / (len(ids) ** 2))))} iterations",
             "background_stars": stars, "stars_are": "decoration, not data"}
    caption = (f"The picture behind the title is computed from this workspace: {facts['units']} units as points, sized by "
               f"their members ({facts['members_total']:,} in all) and coloured by chapter ({n_chap}); "
               f"{facts['edges']} lines are the dependences between units. Units with a note: "
               f"{facts['units_with_note']}; the others are drawn dim.")
    return _svg("The units of the artifact as a constellation", desc, "".join(parts)), facts, caption


# ------------------------------------------------------------------------------------------- zeta on the critical line
def _bernoulli(m: int) -> list:
    B = [Fraction(1)]
    for n in range(1, m + 1):
        B.append(-sum(Fraction(math.comb(n + 1, k)) * B[k] for k in range(n)) / (n + 1))
    return B


_B = None


def zeta_em(s: complex, N: int = 40, K: int = 12) -> complex:
    """zeta(s) by Euler-Maclaurin: N terms, K Bernoulli corrections (accurate for Re s > -2K+1, |s| < 2 pi N)."""
    global _B
    if _B is None:
        _B = [float(b) for b in _bernoulli(2 * 12 + 2)]
    total = sum(cmath.exp(-s * math.log(n)) for n in range(1, N))
    total += cmath.exp((1 - s) * math.log(N)) / (s - 1) + 0.5 * cmath.exp(-s * math.log(N))
    rising = s
    for k in range(1, K + 1):
        if k > 1:
            rising *= (s + 2 * k - 3) * (s + 2 * k - 2)
        total += _B[2 * k] / math.factorial(2 * k) * rising * cmath.exp((-s - 2 * k + 1) * math.log(N))
    return total


def rs_theta(t: float) -> float:
    """The Riemann-Siegel theta function by its asymptotic series (accurate for t >= 10)."""
    return ((t / 2) * math.log(t / (2 * math.pi)) - t / 2 - math.pi / 8 + 1 / (48 * t) + 7 / (5760 * t ** 3)
            + 31 / (80640 * t ** 5) + 127 / (430080 * t ** 7))


def hardy_z(t: float) -> float:
    """Hardy's Z(t) = exp(i theta(t)) zeta(1/2 + it), real for real t."""
    z = cmath.exp(1j * rs_theta(t)) * zeta_em(complex(0.5, t), N=max(30, int(abs(t) / 3) + 1))
    return z.real


def _bisect(a: float, b: float, fa: float) -> float:
    for _ in range(55):
        m = 0.5 * (a + b)
        fm = hardy_z(m)
        if fa * fm <= 0:
            b = m
        else:
            a, fa = m, fm
    return 0.5 * (a + b)


def zeros_below(t_max: float, step: float, t0: float = 10.0) -> list:
    """The ordinates of the zeros of Z in (t0, t_max]: sign changes on a grid of the given step, refined by bisection."""
    out, t, zt = [], t0, hardy_z(t0)
    while t < t_max:
        t2 = min(t + step, t_max)
        z2 = hardy_z(t2)
        if zt * z2 < 0:
            out.append(_bisect(t, t2, zt))
        t, zt = t2, z2
    return out


def rdp(pts: list, eps: float) -> list:
    """Ramer-Douglas-Peucker simplification, iterative; the indices that are kept."""
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        if b <= a + 1:
            continue
        (ax, ay), (bx, by) = pts[a], pts[b]
        dx, dy = bx - ax, by - ay
        n = math.hypot(dx, dy)
        best, bi = -1.0, a
        for i in range(a + 1, b):
            px, py = pts[i][0] - ax, pts[i][1] - ay
            d = math.hypot(px, py) if n == 0 else abs(dx * py - dy * px) / n
            if d > best:
                best, bi = d, i
        if best > eps:
            keep[bi] = True
            stack += [(a, bi), (bi, b)]
    return [i for i, k in enumerate(keep) if k]


def zeta_critical_line(t_max: float = 80.0, dt: float = 0.005, chunks: int = 28):
    """(svg, facts, caption): the curve t -> zeta(1/2 + it), 0 <= t <= t_max, with its zeros checked two ways."""
    if t_max < 20:
        raise ValueError("web.figure.t_max must be at least 20 (Hardy's Z is computed by an asymptotic series from t = 10)")
    n = int(round(t_max / dt))
    zs = [zeta_em(complex(0.5, i * dt)) for i in range(n + 1)]
    grid = zeros_below(t_max, dt)                              # way 1: sign changes of Z on the plotting grid
    scan = zeros_below(t_max, 0.05)                            # way 2: an independent scan with another step
    if len(grid) != len(scan) or any(abs(a - b) > 1e-6 for a, b in zip(grid, scan)):
        raise SystemExit(f"zeta figure: the two zero searches disagree ({len(grid)} against {len(scan)} zeros)")
    resid = max(abs(zeta_em(complex(0.5, g))) for g in grid)
    if resid > 1e-6:
        raise SystemExit(f"zeta figure: |zeta(1/2 + i gamma)| = {resid:.2e} at a zero; the curve would miss the origin")
    expected = rs_theta(t_max) / math.pi + 1.0                 # N(T) = theta(T)/pi + 1 + S(T), with |S(T)| < 1 here
    if abs(len(grid) - expected) > 1.0:
        raise SystemExit(f"zeta figure: {len(grid)} zeros against the counting function's {expected:.2f}")
    re_ = [z.real for z in zs]
    im_ = [z.imag for z in zs]
    cx, cy = (max(re_) + min(re_)) / 2, (max(im_) + min(im_)) / 2
    sc = min(0.94 * W / (max(re_) - min(re_)), 0.94 * H / (max(im_) - min(im_)))
    P = [(W / 2 + (a - cx) * sc, H / 2 - (b - cy) * sc) for a, b in zip(re_, im_)]
    Q = [P[i] for i in rdp(P, 0.12)]
    lo, hi = (0x64, 0x74, 0x8b), (0x7d, 0xb4, 0xff)
    body = []
    per = max(1, math.ceil((len(Q) - 1) / chunks))
    for j in range(chunks):
        seg = Q[j * per:(j + 1) * per + 1]
        if len(seg) < 2:
            continue
        u = j / max(chunks - 1, 1)
        col = "#%02x%02x%02x" % tuple(round(a + (b - a) * u) for a, b in zip(lo, hi))
        body.append(f'<path d="M{" L".join(f"{_f(x)},{_f(y)}" for x, y in seg)}" fill="none" stroke="{col}" '
                    f'stroke-width="0.8" opacity="{_f(0.35 + 0.6 * u)}"/>')
    body.append(f'<circle cx="{_f(W / 2 - cx * sc)}" cy="{_f(H / 2 + cy * sc)}" r="3.2" fill="#e2e8f0" opacity="0.95"/>')
    desc = (f"Computed curve of zeta(1/2 + it) for 0 <= t <= {t_max:g} in the complex plane; it passes through the "
            f"origin at each of the {len(grid)} zeros on the critical line in that range.")
    svg = _svg("The curve t -> zeta(1/2 + it)", desc, "".join(body))
    facts = {"recipe": "zeta-critical-line", "t_max": t_max, "samples": n + 1, "n_zeros": len(grid),
             "zeros": [round(g, 6) for g in grid], "points": len(Q), "svg_bytes": len(svg.encode()),
             "method": f"zeta(1/2+it) by Euler-Maclaurin (cmath) on a grid of step {dt:g}, simplified to {len(Q)} points "
                       f"(Douglas-Peucker, 0.12 px); zeros from sign changes of Hardy's Z for t >= 10, refined by bisection",
             "checks": {"two_searches_agree": {"grid_step": dt, "scan_step": 0.05, "max_difference":
                                               max((abs(a - b) for a, b in zip(grid, scan)), default=0.0)},
                        "max_abs_zeta_at_zeros": resid,
                        "counting_function": {"zeros_found": len(grid), "theta_over_pi_plus_1": round(expected, 4)}}}
    caption = (f"The curve behind the title is computed: t ↦ ζ(½ + it) in the complex plane for 0 ≤ t ≤ {t_max:g}, from "
               f"{facts['samples']:,} samples; it passes through the origin at each of the {facts['n_zeros']} zeros on the "
               f"critical line in that range.")
    return svg, facts, caption


# ------------------------------------------------------------------------------------------------------- the dispatch
def custom(path: Path):
    text = Path(path).read_text(encoding="utf-8")
    text = re.sub(r"^<\?xml[^>]*\?>\s*", "", text)
    if "<svg" not in text:
        raise ValueError(f"{path} is not an SVG file")
    return text, {"recipe": "custom", "file": Path(path).name, "svg_bytes": len(text.encode())}, ""


def make(ws: Path, cfg: dict, base: Path | None = None):
    """(svg or None, facts, caption) for web.figure of the configuration. `base` resolves a path to the user's SVG."""
    fig = cfg["figure"]
    recipe = fig.get("recipe", "constellation")
    if recipe == "none":
        return None, {"recipe": "none"}, ""
    if recipe == "constellation":
        svg, facts, cap = constellation(Path(ws), cfg)
    elif recipe == "zeta-critical-line":
        svg, facts, cap = zeta_critical_line(float(fig.get("t_max", 80)))
    else:
        for root in (base, ws, Path.cwd()):
            if root is not None and (Path(root) / recipe).is_file():
                svg, facts, cap = custom(Path(root) / recipe)
                break
        else:
            raise ValueError(f'web.figure.recipe {recipe!r} is neither "constellation", "zeta-critical-line", "none" '
                             "nor the path of an SVG file")
    return svg, facts, fig.get("caption") or cap


def for_page(svg: str) -> str:
    """The SVG as the hero's background: no XML prolog, scaled to the box (slice), its size attributes parked."""
    svg = re.sub(r"^<\?xml[^>]*\?>\s*", "", svg)
    return svg.replace('width="', 'data-w="', 1).replace('height="', 'data-h="', 1).replace(
        "<svg ", '<svg preserveAspectRatio="xMidYMid slice" ', 1)
