/* The proof in layers: the page script. No library but KaTeX; nothing is fetched from elsewhere.
   Data (written by tools/layers.py): data/graph.json (every result, its layer, what its proof quotes),
   data/n/<slug>.json (a note: statements, proofs, Lean, its macros), data/sp/<slug>.json (structured proofs),
   data/lib/<k>.json (the library results). The reader's marks, notes and preferences stay in this browser
   (localStorage). */
(() => {
  'use strict';
  const doc = document;
  const $ = (s, r = doc) => r.querySelector(s);
  const h = (tag, cls, html) => { const e = doc.createElement(tag); if (cls) { e.className = cls; } if (html != null) { e.innerHTML = html; } return e; };
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const KIND = { T: 'Theorem', L: 'Lemma', P: 'Proposition', C: 'Corollary', X: 'Statement', D: 'Definition', S: 'Setting',
    N: 'Conventions', R: 'Remark', E: 'Example', I: 'Input', B: 'Library' };
  const RESULT = new Set(['T', 'L', 'P', 'C', 'X']);
  const CLASS = { n: 'named result', s: 'substantial result', e: 'elementary fact', d: 'definition' };
  const trust = (ctx) => ctx.command === '\\htmlData';
  // the fields of mathematics: the reference categorical palette, in fixed order (validated for adjacent groups)
  const PALETTE = ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17', '#6a4ce2', '#ec4647'];
  const fieldColor = (k) => (k == null ? '#A9B6C4' : PALETTE[k % PALETTE.length]);
  const fieldName = (n) => (n.fd == null || !G.fields || !G.fields[n.fd] ? '' : G.fields[n.fd].name);
  const fieldTag = (n) => (n.fd == null ? '' : '<span class="fld" style="--fc:' + fieldColor(n.fd) + '">' + esc(fieldName(n)) + '</span>');
  const fieldDot = (n) => (n.fd == null ? '' : '<span class="fdot" style="--fc:' + fieldColor(n.fd) + '" title="' + esc(fieldName(n)) + '"></span>');
  let G = null, byId = new Map(), usedBy = [], store = null, KEY = 'rb-layers';
  const panes = [];
  const stage = $('#panes');
  const reduced = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);

  // ------------------------------------------------------------------ preferences (previews on hover), kept in this browser
  const PREF = 'rb-layers:prefs';
  const prefs = (() => { try { return Object.assign({ previews: true }, JSON.parse(localStorage.getItem(PREF) || '{}')); } catch (e) { return { previews: true }; } })();
  const savePrefs = () => { try { localStorage.setItem(PREF, JSON.stringify(prefs)); } catch (e) { /* private mode */ } };

  // ------------------------------------------------------------------ data
  const cache = new Map();
  const getJSON = (p) => {
    if (!cache.has(p)) { cache.set(p, fetch(p).then((r) => { if (!r.ok) { throw new Error(p + ': ' + r.status); } return r.json(); })); }
    return cache.get(p);
  };
  const noteShard = (slug) => getJSON('data/n/' + slug + '.json');
  const spShard = (slug) => getJSON('data/sp/' + slug + '.json').catch(() => ({}));
  const libEntry = (n) => getJSON('data/lib/' + n.b + '.json').then((d) => d[n.id.slice(4)] || null).catch(() => null);
  const N = (i) => G.nodes[i];
  const isLib = (n) => n.k === 'B';
  const slugOf = (n) => (n.n != null && n.n >= 0 ? G.notes[n.n].slug : null);
  const labelOf = (n) => n.id.slice(n.id.indexOf('/') + 1);
  const noteOf = (n) => (n.n != null && n.n >= 0 ? G.notes[n.n] : null);
  const chapterTitle = (num) => ((G.chapters || []).find((c) => c.numeral === num) || {}).title || '';
  const target = (i) => { const n = N(i); return n.k === 'I' && n.is && n.is.length === 1 ? n.is[0] : i; };
  function prefetch(t) {        // while the pointer rests on a reference, its statement is fetched: the click is then instant
    let i = null;
    if (t.dataset.n != null) { i = byId.get(t.dataset.n); } else if (t.dataset.i != null) { i = +t.dataset.i; }
    if (i == null || Number.isNaN(i) || !N(i)) { return; }
    const n = N(target(i));
    if (isLib(n)) { libEntry(n); } else if (slugOf(n)) { noteShard(slugOf(n)).catch(() => null); }
  }

  // ------------------------------------------------------------------ depth colours: one blue ramp, surface to bedrock
  function tone(L) {
    if (L == null) { return '#A3AFBD'; }
    const t = G.deepest ? L / G.deepest : 0;
    return 'hsl(211 ' + Math.round(46 + 14 * t) + '% ' + Math.round(63 - 45 * t) + '%)';
  }
  const ink = (L) => (L == null || (G.deepest ? L / G.deepest : 0) < 0.24 ? '#10253D' : '#FFFFFF');
  const chip = (n, cls) => '<span class="chip' + (n.L == null ? ' none' : '') + (cls ? ' ' + cls : '') + '" style="--tone:' + tone(n.L) + ';color:' + (n.L == null ? '' : ink(n.L)) + '">'
    + (cls === 'lay' ? (n.L == null ? 'off the descent' : 'Layer ' + n.L) : (n.L == null ? '–' : n.L)) + '</span>';

  // ------------------------------------------------------------------ text with formulas
  function texText(s) {        // a title or a short text written in TeX: html with formula spans
    const parts = String(s || '').split(/(?<!\\)\$/);
    return parts.map((p, k) => (k % 2 ? '<span class="m">' + esc(p) + '</span>' : esc(p
      .replace(/\\(emph|textit|kw)\{([^{}]*)\}/g, '$2').replace(/\\(textup|textrm|text|mbox)\{([^{}]*)\}/g, '$2')
      .replace(/~/g, ' ').replace(/---/g, '—').replace(/--/g, '–').replace(/``/g, '“').replace(/''/g, '”')
      .replace(/\\[,;:]/g, ' ').replace(/\\[A-Za-z]+\*?/g, '').replace(/[{}]/g, '')))).join('');
  }
  function overlayText(s) {   // a step of a structured proof: $…$ formulas and `Lean names`
    return String(s || '').split(/((?<!\\)\$[^$]+\$|`[^`]+`)/).map((p) => {
      if (p.startsWith('$') && p.endsWith('$') && p.length > 1) { return '<span class="m">' + esc(p.slice(1, -1)) + '</span>'; }
      if (p.startsWith('`') && p.endsWith('`') && p.length > 1) { return '<code>' + esc(p.slice(1, -1)) + '</code>'; }
      return esc(p);
    }).join('');
  }
  function typeset(root, macros, slug) {
    if (!window.katex) { return; }
    root.querySelectorAll('.m:not([data-k]), .dm:not([data-k])').forEach((e) => {
      const own = e.closest('[data-note]');                 // the title of a result of another note: its own macros
      if (own && own.dataset.note !== slug) { return; }
      const tex = e.textContent;
      e.dataset.k = '1';
      try {
        window.katex.render(tex, e, { displayMode: e.classList.contains('dm'), throwOnError: false, strict: 'ignore', trust, macros: macros || {} });
      } catch (err) { e.classList.add('bad'); e.textContent = tex; }
    });
    fitWide(root);
  }
  // A formula and the punctuation after it share a no-wrap wrapper (.nw), so the punctuation never starts a line.
  // Only a formula wider than the line it stands in may break between its terms (.brk), measured once it is drawn.
  function fitWide(root) {
    if (!root) { return; }
    const all = [...root.querySelectorAll('.nw')];
    all.forEach((e) => e.classList.remove('brk'));
    all.filter((e) => {
      const box = e.closest('p, div, li, td, h4');
      const w = box ? box.clientWidth : 0;
      return w > 0 && e.getBoundingClientRect().width > w + 1;
    }).forEach((e) => e.classList.add('brk'));
  }
  function typesetFor(root, slug) {
    if (!slug) { typeset(root, {}, null); return Promise.resolve(); }
    return noteShard(slug).then((sh) => typeset(root, sh.macros, slug)).catch(() => typeset(root, {}, slug));
  }
  function typesetAll(root, slug, macros) {     // the pane's own formulas, then each listed title with its note's macros
    if (macros) { typeset(root, macros, slug); }
    const others = new Set([...root.querySelectorAll('[data-note]')].map((e) => e.dataset.note).filter((s) => s !== slug));
    return Promise.all([...others].map((s) => typesetFor(root, s))).then(() => (macros ? null : typesetFor(root, slug)));
  }
  const leanNames = (h) => h.replace(/\b((?:Lib|New|Mathlib|Main|Statements)\.[A-Za-z0-9_.'’]+[A-Za-z0-9_])/g, '<code>$1</code>');
  const texOr = (e, f, plain) => (e && e.tex && e.tex[f] ? overlayText(e.tex[f]) : leanNames(esc(plain || '')));
  function mdText(s) {        // the reader's notes: paragraphs, $formulas$, **bold**, *italic*, `code`
    return String(s || '').trim().split(/\n\s*\n/).map((para) => '<p>' + para.split(/((?<!\\)\$\$[\s\S]+?\$\$|(?<!\\)\$[^$]+\$|`[^`]+`)/).map((p) => {
      if (/^\$\$[\s\S]+\$\$$/.test(p)) { return '<span class="dm">' + esc(p.slice(2, -2)) + '</span>'; }
      if (/^\$[^$]+\$$/.test(p)) { return '<span class="m">' + esc(p.slice(1, -1)) + '</span>'; }
      if (/^`[^`]+`$/.test(p)) { return '<code>' + esc(p.slice(1, -1)) + '</code>'; }
      return esc(p).replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>').replace(/\*([^*]+)\*/g, '<i>$1</i>').replace(/\n/g, '<br>');
    }).join('') + '</p>').join('');
  }

  // ------------------------------------------------------------------ the reader's marks and notes
  function loadStore() { try { return JSON.parse(localStorage.getItem(KEY) || '{}') || {}; } catch (e) { return {}; } }
  let saveT = null;
  function save() {
    clearTimeout(saveT);
    saveT = setTimeout(() => { try { localStorage.setItem(KEY, JSON.stringify(store)); } catch (e) { /* private mode */ } }, 150);
    counts();
  }
  function seen(i) { const id = N(i).id; if (!store.seen[id]) { store.seen[id] = Date.now(); save(); } }
  function counts() {
    const s = Object.keys(store.seen).length, d = Object.keys(store.dug).length, nn = Object.keys(store.notes).filter((k) => store.notes[k]).length;
    $('#progress').textContent = s ? s + (d ? ' · ' + d + '✓' : '') : '';
    $('#notecount').textContent = nn || d ? String(nn + d) : '';
    gaugeProgress();
  }
  function marks(root) {      // dots on references and rows: seen (blue) and digested (gold)
    root.querySelectorAll('a.r[data-n]').forEach((a) => {
      const i = byId.get(a.dataset.n);
      if (i == null) { return; }
      const id = N(target(i)).id;
      a.classList.toggle('seen', !!store.seen[id]);
      a.classList.toggle('dug', !!store.dug[id]);
    });
    root.querySelectorAll('.q[data-i] .dot').forEach((d) => {
      const id = N(+d.closest('.q').dataset.i).id;
      d.className = 'dot' + (store.dug[id] ? ' dug' : store.seen[id] ? ' seen' : '');
    });
    const open = new Set(panes.map((p) => p.i));
    root.querySelectorAll('.q[data-i]').forEach((q) => q.classList.toggle('open', open.has(+q.dataset.i)));
  }

  // ------------------------------------------------------------------ the gauge: one row per layer
  function buildGauge() {
    const g = $('#gauge');
    g.innerHTML = '<div class="gcap">surface<br>the theorem</div>';
    const max = Math.max(...G.counts), libBy = G.counts.map(() => 0);
    G.nodes.forEach((n) => { if (n.L != null && isLib(n)) { libBy[n.L] += 1; } });
    G.counts.forEach((c, L) => {
      const r = h('div', 'lrow');
      r.dataset.l = L;
      r.style.setProperty('--tone', tone(L));
      r.title = 'Layer ' + L + ': ' + (c - libBy[L]) + ' of the notes' + (libBy[L] ? ', ' + libBy[L] + ' of the library' : '') + (L === G.deepest ? ' (the deepest)' : '') + '. Click for the map.';
      r.innerHTML = '<span class="ln">' + L + '</span><span class="lb"><i style="width:' + Math.max(8, Math.round(100 * Math.log(1 + c) / Math.log(1 + max))) + '%"></i><b></b></span>';
      r.addEventListener('click', () => openMap(L));
      g.appendChild(r);
    });
    g.insertAdjacentHTML('beforeend', '<div class="gcap bot">the deepest<br>layer</div>');
  }
  function gaugeProgress() {
    if (!G) { return; }
    const seenBy = new Array(G.counts.length).fill(0);
    for (const id of Object.keys(store.seen)) { const i = byId.get(id); if (i != null && N(i).L != null) { seenBy[N(i).L] += 1; } }
    doc.querySelectorAll('#gauge .lrow').forEach((r) => {
      const L = +r.dataset.l, i = r.querySelector('i'), b = r.querySelector('b');
      b.style.width = 'calc(' + i.style.width + ' * ' + (G.counts[L] ? seenBy[L] / G.counts[L] : 0).toFixed(4) + ')';
      r.title = r.title.replace(/( You have opened \d+\.)?$/, seenBy[L] ? ' You have opened ' + seenBy[L] + '.' : '');
    });
  }
  function gaugeOpen() {
    const on = new Set(panes.map((p) => N(p.i).L).filter((L) => L != null));
    doc.querySelectorAll('#gauge .lrow').forEach((r) => r.classList.toggle('on', on.has(+r.dataset.l)));
  }

  // ------------------------------------------------------------------ the stage: where each pane comes to rest, and the motion
  const paneW = () => (panes[0] ? panes[0].el.offsetWidth : 700);
  const spineW = () => { const s = panes[0] && panes[0].el.querySelector('.spine'); return s ? s.offsetWidth : 0; };
  const startLeft = (j) => Math.max(0, j * (paneW() - spineW()));     // pane j just after the stacked spines of 0..j-1
  function leftFor(k) {        // the scroll position that shows pane k whole; a covered pane never shows a sliver of its text
    const W = paneW(), S = spineW(), C = stage.clientWidth;
    let L = Math.min(startLeft(k), Math.max(0, (k + 1) * W - C));
    let j = 0;
    while (j < k && (j + 1) * W - L <= (j + 1) * S) { j += 1; }            // panes before j lie stacked, their spines showing
    const vis = Math.min(W, (j + 1) * W - L - j * S) - S;                   // how much of pane j's text shows beside pane j+1
    if (j < k && vis > 0 && vis < 0.45 * (W - S)) { L = startLeft(j + 1); }  // a sliver: stack pane j as well
    return L;
  }
  function firstShown() {      // the first pane that is not stacked under the next one
    const W = paneW(), S = spineW(), L = stage.scrollLeft;
    let j = 0;
    while (j < panes.length - 1 && (j + 1) * W - L <= (j + 1) * S + 1) { j += 1; }
    return j;
  }
  let anim = null;
  function animateTo(to, instant) {
    if (anim) { cancelAnimationFrame(anim); anim = null; }
    const from = stage.scrollLeft, d = to - from;
    if (instant || reduced || Math.abs(d) < 1) { stage.scrollLeft = to; navState(); return; }
    const dur = Math.min(560, 280 + Math.abs(d) * 0.16), t0 = performance.now();
    const step = (t) => {
      const x = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - x, 3);      // ease out: quick start, soft landing
      stage.scrollLeft = from + d * e;
      if (x < 1) { anim = requestAnimationFrame(step); } else { anim = null; navState(); }
    };
    anim = requestAnimationFrame(step);
  }
  ['wheel', 'touchstart', 'pointerdown'].forEach((t) => stage.addEventListener(t, () => { if (anim) { cancelAnimationFrame(anim); anim = null; } }, { passive: true }));
  function scrollToPane(k, instant) { spacer(); animateTo(leftFor(k), instant); }
  function prevPane() { const j = firstShown(); if (stage.scrollLeft > 2) { spacer(); animateTo(j > 0 ? startLeft(j - 1) : 0); } }
  function nextPane() {
    if (!panes.length) { return; }
    const end = leftFor(panes.length - 1);
    if (stage.scrollLeft < end - 2) { spacer(); animateTo(Math.min(end, startLeft(firstShown() + 1))); }
  }
  function spacer() {          // room after the last pane, so that it can come to rest at its place in the stack
    let sp = stage.querySelector('.spacer');
    if (!sp) { sp = h('div', 'spacer'); }
    stage.appendChild(sp);
    sp.style.flex = '0 0 ' + Math.max(0, stage.clientWidth - paneW()) + 'px';
  }

  // ------------------------------------------------------------------ panes
  function makePane(i, k) {
    const n = N(i);
    const el = h('section', 'pane loading k-' + n.k);
    el.style.setProperty('--i', k);
    el.style.setProperty('--z', k + 1);
    el.style.setProperty('--tone', tone(n.L));
    el.dataset.i = i;
    el.setAttribute('aria-label', n.d);
    const sp = h('div', 'spine', '<span><em>' + (n.L == null ? '·' : n.L) + '</em>&ensp;' + esc(n.d) + '</span>');
    sp.title = n.d + (n.L == null ? '' : ' · layer ' + n.L);
    sp.addEventListener('click', () => scrollToPane(+el.style.getPropertyValue('--i')));
    // what is known at once (the graph): the layer and the name; the statement follows when its note has arrived
    const body = h('div', 'pbody', '<header class="ph"><div class="meta">' + chip(n, 'lay') + fieldTag(n) + '</div><h2>'
      + (isLib(n) ? '<code>' + esc(n.d) + '</code>' : '<span class="lbl">' + esc(n.d) + '</span>') + '</h2></header>'
      + '<div class="skel" aria-hidden="true"><i></i><i></i><i></i><i></i></div>');
    el.append(sp, body);
    return { i, k, el, body };
  }
  function truncate(k) { while (panes.length > k) { panes.pop().el.remove(); } }
  function openAt(k, i, how) {
    i = target(i);
    if (panes[k] && panes[k].i === i) { scrollToPane(k); return; }
    hideCards();
    truncate(k);
    const p = makePane(i, k);
    panes.push(p);
    stage.insertBefore(p.el, stage.querySelector('.ghostpane, .spacer'));
    if (how !== 'instant' && !reduced) {
      p.el.classList.add('enter');
      p.el.addEventListener('animationend', () => p.el.classList.remove('enter'), { once: true });
    }
    fill(p);
    seen(i);
    after(how);
    requestAnimationFrame(() => scrollToPane(k, how === 'instant'));
  }
  function openPath(list, how) {
    hideCards();
    truncate(0);
    list.forEach((i, k) => { const p = makePane(target(i), k); panes.push(p); stage.insertBefore(p.el, stage.querySelector('.ghostpane, .spacer')); fill(p); seen(target(i)); });
    after(how);
    requestAnimationFrame(() => scrollToPane(panes.length - 1, how === 'replace' || how === 'instant'));
  }
  function ghost() {           // the empty place where the next layer opens
    const old = stage.querySelector('.ghostpane');
    if (old) { old.remove(); }
    if (panes.length !== 1) { return; }
    const g = h('div', 'ghostpane', '<div><b>Layer 1 opens here</b>Choose a result that the proof quotes, in the text or in the list under it, or press <span class="kb">Go deeper</span>.</div>');
    stage.insertBefore(g, stage.querySelector('.spacer'));
  }
  // the browser's history holds the paths; its index here tells whether Back and Forward can go anywhere
  let hix = 0, hmax = 0;
  function after(how) {
    ghost();
    gaugeOpen();
    marks(stage);
    const hash = '#p=' + panes.map((p) => encodeURIComponent(N(p.i).id)).join(',');
    if (how === 'replace' || how === 'instant') { history.replaceState({ ix: hix }, '', hash); } else if (location.hash !== hash) { hix += 1; hmax = hix; history.pushState({ ix: hix }, '', hash); }
    navState();
  }
  function pathTo(i) {
    const p = [i];
    const seenUp = new Set([i]);
    while (N(p[0]).up != null && !seenUp.has(N(p[0]).up)) { seenUp.add(N(p[0]).up); p.unshift(N(p[0]).up); }
    return p;
  }
  function goTo(i) {         // from the find box or the map: the way down from the root to i
    i = target(i);
    const n = N(i);
    if (n.L != null) { openPath(pathTo(i)); return; }
    openAt(panes.length, i);
  }
  function goHome() { if (G && !(panes.length === 1 && panes[0].i === G.root)) { openPath([G.root]); } }
  function quotedOrder(n, i) {   // what "Go deeper" walks through: the results the text quotes, those only the formal proof uses, then definitions
    const u = (n.u || []).filter((j) => j !== i), f = (n.f || []).filter((j) => j !== i && !u.includes(j));
    const [ru, du] = split(u), [rf] = split(f);
    return ru.concat(rf, du);
  }
  function deeper(p) {         // the next result to read: one that has not been opened, that opens further, one layer down
    if (!p) { return; }
    const n = N(p.i), order = quotedOrder(n, p.i);
    if (!order.length) { toast('The descent ends here: this result quotes nothing.'); return; }
    const opensOn = (j) => { const m = N(target(j)); return (m.u && m.u.length) || (m.f && m.f.length) ? 0 : 1; };
    const below = (j) => (n.L != null && N(target(j)).L === n.L + 1 ? 0 : 1);
    const ranked = order.map((j, k) => [j, opensOn(j), below(j), k]).sort((x, y) => x[1] - y[1] || x[2] - y[2] || x[3] - y[3]).map((x) => x[0]);
    const open = new Set(panes.map((q) => q.i));
    const next = ranked.find((j) => !store.seen[N(target(j)).id] && !open.has(target(j)));
    if (next == null) { toast('You have opened every result this proof quotes; here is the first again.'); }
    openAt(p.k + 1, next == null ? ranked[0] : next);
  }

  // ------------------------------------------------------------------ the content of a pane
  function rows(list, k) {
    return '<ul class="rows">' + list.map((i) => row(i)).join('') + '</ul>';
  }
  function row(i) {
    const n = N(i), nt = noteOf(n);
    const name = isLib(n) ? '<code>' + esc(n.d) + '</code>' : esc(n.d);
    const ttl = !isLib(n) && n.t ? ' <span class="ttl" data-note="' + esc(slugOf(n)) + '">' + texText(n.t) + '</span>' : '';
    const where = fieldDot(n) + (isLib(n) ? 'Library · ' + (CLASS[n.c] || 'declaration') : nt ? (nt.chapter ? nt.chapter + ' · ' : '') + esc(nt.title) : '');
    return '<li class="q" tabindex="0" data-i="' + i + '">' + chip(n) + '<span class="qt"><b>' + name + '</b>' + ttl + '<span class="qn">'
      + where + '</span></span><span class="st"><span class="dot"></span></span></li>';
  }
  function split(list) {
    const res = [], defs = [];
    list.forEach((i) => { const n = N(i); (RESULT.has(n.k) || (isLib(n) && n.c !== 'd') ? res : defs).push(i); });
    return [res, defs];
  }
  function libSays(root) {     // the library rows: what each result says, from its file
    root.querySelectorAll('.q[data-i]').forEach((q) => {
      const n = N(+q.dataset.i);
      if (!isLib(n) || q.dataset.says) { return; }
      q.dataset.says = '1';
      libEntry(n).then((e) => {
        if (!e || !e.says) { return; }
        const typeset_ = e.tex && e.tex.says;
        const s = typeset_ ? overlayText(e.tex.says) : esc(e.says.length > 160 ? e.says.slice(0, 157) + '…' : e.says);
        q.querySelector('.qn').insertAdjacentHTML('beforebegin', ' <span class="ttl says">' + s + '</span>');
        typeset(q.querySelector('.says'), {}, null);
      });
    });
  }
  function findLinks(ref) {    // a reference as the catalogue writes it: search it, no address is guessed
    const q = encodeURIComponent(String(ref).replace(/\s+/g, ' ').slice(0, 220));
    return '<span class="find">find it: <a href="https://zbmath.org/?q=' + q + '" target="_blank" rel="noopener">zbMATH Open ↗</a> · '
      + '<a href="https://scholar.google.com/scholar?q=' + q + '" target="_blank" rel="noopener">Google Scholar ↗</a></span>';
  }
  function readHref(slug, label) { return '../note-' + slug + '.html#at=i-' + encodeURIComponent(label); }
  function tally() {          // results on the way down: of the notes, and of the library
    let notes = 0, lib = 0;
    G.nodes.forEach((n) => { if (n.L != null) { if (isLib(n)) { lib += 1; } else { notes += 1; } } });
    return { notes, lib };
  }
  function intro() {
    const t = tally(), fmt = (x) => x.toLocaleString('en');
    return '<div class="intro"><p><b>Start here.</b> This is the surface: the final theorem. Its proof quotes other results, and each of '
      + 'them opens beside it, one layer deeper. The way down has ' + (G.deepest + 1) + ' layers: ' + fmt(t.notes) + ' results of the notes, '
      + 'whose proofs open further, and ' + fmt(t.lib) + ' results of the background library, where the descent ends. '
      + 'Go as deep as you like, wherever you like; <i>Go deeper</i> opens the next result you have not read, preferring those that lead further down.</p>'
      + '<p>Rest the pointer on a symbol for its definition, or on a reference for its statement: the preview opens beside the pane, '
      + 'and <i>Pin</i> keeps it. Mark a result <i>digested</i> once you have understood it, and keep your own notes beside it: they stay '
      + 'in this browser.</p>'
      + (G.lede ? '<p class="claim">' + esc(G.lede) + '</p>' : '') + '</div>';
  }
  function head(n, p, extra) {
    const nt = noteOf(n);
    const where = isLib(n) ? '<span class="where">Library · ' + esc(CLASS[n.c] || 'declaration') + '</span>'
      : '<span class="where">' + (nt.chapter ? 'Chapter ' + nt.chapter + ' · ' + esc(chapterTitle(nt.chapter)) + ' · ' : '')
        + '<a href="' + nt.href + '" target="_blank" rel="noopener" title="the note in the reading site">' + esc(nt.title) + '</a></span>';
    const canDig = quotedOrder(n, p.i).length > 0;
    return '<header class="ph"><div class="meta">' + chip(n, 'lay') + fieldTag(n) + where + '</div>' + extra
      + '<div class="acts"><button class="dig" type="button" aria-pressed="' + !!store.dug[n.id] + '">Digested</button>'
      + (canDig ? '<button class="deeper" type="button" title="Open the next result this proof quotes that you have not opened yet, preferring those that lead further down (G)">Go deeper'
        + '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 3v9M4 8.5l4 4 4-4" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg></button>' : '')
      + (!isLib(n) && n.p ? '<a class="ghost" href="' + readHref(slugOf(n), labelOf(n)) + '" target="_blank" rel="noopener">Read it in the note · p. ' + n.p + '</a>' : '')
      + (p.k > 0 ? '<button class="ghost cls" type="button" title="Close this pane and those after it">Close</button>' : '') + '</div></header>';
  }
  function quotes(n, i) {
    let out = '';
    const u = (n.u || []).filter((j) => j !== i);
    if (u.length) {
      const [res, defs] = split(u);
      out += '<section class="quotes"><h3>Quoted in this proof <span class="n">· ' + u.length + '</span></h3>';
      if (res.length) { out += rows(res); }
      if (defs.length) { out += '<div class="grp">Definitions and settings</div>' + rows(defs); }
      out += '</section>';
    }
    const s = (n.s || []).filter((j) => j !== i && !u.includes(j));
    if (s.length) { out += '<section class="quotes"><h3>Named in the statement <span class="n">· ' + s.length + '</span></h3>' + rows(s) + '</section>'; }
    const f = (n.f || []).filter((j) => j !== i);
    if (f.length) {
      const notesRes = f.filter((j) => !isLib(N(j)) && RESULT.has(N(j).k)), libRes = f.filter((j) => isLib(N(j)) && N(j).c !== 'd');
      const defs = f.filter((j) => !notesRes.includes(j) && !libRes.includes(j));
      out += '<details class="more formal"><summary>The formal proof also uses <span class="n">· ' + f.length + '</span></summary>'
        + '<p class="note-lead">Declarations that the Lean proof uses and the text above does not name: the edges of the kernel export and the uses recorded by the structured proof.</p>'
        + (notesRes.length ? '<div class="grp">Results of the notes · ' + notesRes.length + '</div>' + rows(notesRes) : '')
        + (libRes.length ? '<div class="grp">Results of the library · ' + libRes.length + '</div>' + rows(libRes) : '')
        + (defs.length ? '<div class="grp">Definitions · ' + defs.length + '</div>' + rows(defs) : '') + '</details>';
    }
    const up = usedBy[i] || [];
    if (up.length) {
      out += '<details class="more usedby"' + (u.length || f.length ? '' : ' open') + '><summary>Used by <span class="n">· ' + up.length
        + '</span></summary><p class="note-lead">One layer up: the results whose proofs quote this one.</p>' + rows(up) + '</details>';
    }
    return out;
  }
  function mine(n) {
    const txt = store.notes[n.id] || '';
    return '<section class="mine"><h3>My notes</h3><textarea placeholder="What does this say? Why is it true? Formulas in $…$." aria-label="My notes on ' + esc(n.d) + '">'
      + esc(txt) + '</textarea><div class="prev"></div><div class="hint">Kept in this browser only. Export them from “My notes” in the bar.</div></section>';
  }
  function bindPane(p, slug) {
    const n = N(p.i);
    const dig = p.body.querySelector('.dig');
    if (dig) { dig.addEventListener('click', () => toggleDug(p.i)); }
    const dp = p.body.querySelector('.deeper');
    if (dp) { dp.addEventListener('click', () => deeper(panes[+p.el.style.getPropertyValue('--i')])); }
    const cls = p.body.querySelector('.cls');
    if (cls) { cls.addEventListener('click', () => { const k = +p.el.style.getPropertyValue('--i'); truncate(k); after(); if (k > 0) { scrollToPane(k - 1); } }); }
    const ta = p.body.querySelector('.mine textarea'), prev = p.body.querySelector('.mine .prev');
    if (ta) {
      const show = () => { prev.innerHTML = mdText(ta.value); typesetFor(prev, slug); };
      show();
      ta.addEventListener('input', () => { store.notes[n.id] = ta.value; if (!ta.value) { delete store.notes[n.id]; } save(); clearTimeout(ta._t); ta._t = setTimeout(show, 250); });
    }
    p.body.querySelectorAll('details.sp').forEach((d) => d.addEventListener('toggle', () => { if (d.open && !d.dataset.done) { d.dataset.done = '1'; structured(d, n, slug); } }, { once: false }));
    p.body.querySelectorAll('details.more').forEach((d) => d.addEventListener('toggle', () => { if (d.open) { libSays(d); marks(d); } }));
  }
  function toggleDug(i) {
    const id = N(i).id;
    if (store.dug[id]) { delete store.dug[id]; } else { store.dug[id] = Date.now(); }
    save();
    doc.querySelectorAll('.pane').forEach((el) => { if (+el.dataset.i === i) { const b = el.querySelector('.dig'); if (b) { b.setAttribute('aria-pressed', String(!!store.dug[id])); } } });
    marks(stage);
  }
  async function fill(p) {
    const n = N(p.i);
    try {
      if (isLib(n)) { await fillLib(p); } else { await fillItem(p); }
    } catch (err) {
      p.body.innerHTML = '<p class="note-lead">This result could not be loaded (' + esc(err.message) + '). The page needs to be served over http.</p>';
    }
    p.el.classList.remove('loading');
  }
  async function fillItem(p) {
    const n = N(p.i), slug = slugOf(n), sh = await noteShard(slug), it = sh.items[labelOf(n)] || {};
    let html = p.k === 0 && p.i === G.root ? intro() : '';
    html += head(n, p, '<h2><span class="lbl">' + esc(n.d) + '</span>' + (it.ti ? ' <span class="ttl">(' + it.ti + ')</span>' : '') + '</h2>');
    html += '<div class="stmt k-' + n.k + '">' + (it.st || '') + '</div>';
    if (n.k === 'I') {
      html += it.src ? '<p class="note-lead">Source, as the note gives it: ' + it.src + '</p>' : '';
      html += n.is && n.is.length ? '<section class="quotes"><h3>Where this is proved</h3>' + rows(n.is) + '</section>'
        : '<p class="note-lead">The note takes this for granted and names no Lean declaration for it; the note says where it comes from.</p>';
    }
    if (it.pf && it.pf.length) {
      const plainHead = (s) => s.replace(/<a [^>]*>([\s\S]*?)<\/a>/g, '$1');
      html += '<section class="proof"><h3>Proof</h3>' + it.pf.map((pf) => (pf.head && pf.head !== 'Proof' ? '<p class="ph2">' + plainHead(pf.head) + '.</p>' : '') + pf.html).join('') + '</section>';
    } else if (RESULT.has(n.k)) {
      html += '<section class="proof"><h3>Proof</h3><p class="note-lead">The note states this without a proof of its own in this place; what its formal proof uses is listed below.</p></section>';
    }
    html += quotes(n, p.i);
    const nsp = (it.lean || []).filter((l) => l.own && l.proof).length;
    if (nsp) { html += '<details class="more sp"><summary>Structured proof, step by step <span class="n">· level 2</span></summary><div class="spbox"><p class="note-lead">Loading…</p></div></details>'; }
    if (it.lean && it.lean.length) {
      html += '<details class="more"><summary>Lean <span class="n">· ' + it.lean.length + (it.lean.length === 1 ? ' declaration' : ' declarations') + '</span></summary>' + it.lean.map(leanBlock).join('') + '</details>';
    }
    if (sh.summary) {
      html += '<details class="more"><summary>About the note <span class="n">· ' + esc(noteOf(n).title) + '</span></summary>' + sh.summary
        + '<div class="links"><a href="' + noteOf(n).href + '" target="_blank" rel="noopener">Open the note beside its Lean text</a></div></details>';
    }
    html += mine(n);
    p.body.innerHTML = html;
    typesetAll(p.body, slug, sh.macros);
    marks(p.body);
    libSays(p.body.querySelector('.quotes') || p.body);
    bindPane(p, slug);
  }
  function leanBlock(l) {
    const lines = l.lines ? ':' + l.lines[0] + (l.lines[1] !== l.lines[0] ? '–' + l.lines[1] : '') : '';
    return '<div class="lean"><div class="lh"><code>' + esc(l.name) + '</code><span>' + esc(l.kind || '') + '</span><span>' + esc(l.file || '') + lines
      + '</span>' + (l.own ? '' : '<span>(quoted here; proved elsewhere)</span>') + '</div>' + (l.statement ? '<pre>' + esc(l.statement) + '</pre>' : '')
      + '<div class="links">' + (l.gh ? '<a href="' + esc(l.gh) + '" target="_blank" rel="noopener">GitHub, pinned commit ↗</a>' : '')
      + (l.src ? '<a href="../' + esc(l.src) + '" target="_blank" rel="noopener">source in the reading site</a>' : '')
      + (l.proof ? '<a href="../' + esc(l.proof) + '" target="_blank" rel="noopener">structured proof beside the Lean lines</a>' : '') + '</div></div>';
  }
  async function structured(d, n, slug) {
    const box = d.querySelector('.spbox');
    const sp = await spShard(slug);
    const proofs = sp[labelOf(n)] || [];
    if (!proofs.length) { box.innerHTML = '<p class="note-lead">No structured proof is recorded for this statement.</p>'; return; }
    box.innerHTML = '<p class="note-lead">The second reader’s structured proof (level 2): each step renders a few Lean lines, which the program checked against the source.</p>'
      + proofs.map((pr) => {
        const depth = {};
        pr.steps.forEach((s) => { depth[s.id] = s.parent ? (depth[s.parent] || 0) + 1 : 0; });
        return '<div class="lean"><div class="lh"><code>' + esc(pr.name || pr.decl) + '</code><span>' + pr.steps.length + (pr.steps.length === 1 ? ' step' : ' steps') + '</span>'
          + (pr.page ? '<a href="../' + esc(pr.page) + '" target="_blank" rel="noopener">beside the Lean lines ↗</a>' : '') + '</div>'
          + (pr.summary_tex || pr.summary ? '<p class="spsum">' + (pr.summary_tex ? overlayText(pr.summary_tex) : esc(pr.summary)) + '</p>' : '')
          + '<ol class="steps">' + pr.steps.map((s) => '<li class="d' + Math.min(depth[s.id] || 0, 4) + '"><span class="sk">' + esc(s.id) + (s.kind ? ' · ' + esc(s.kind) : '')
            + (s.lines ? ' · l. ' + s.lines[0] + (s.lines[1] !== s.lines[0] ? '–' + s.lines[1] : '') : '') + '</span>' + (s.tex ? overlayText(s.tex) : esc(s.plain || ''))
            + (s.uses && s.uses.length ? '<div class="uses">' + s.uses.map((u) => (typeof u === 'number' ? '<a data-i="' + u + '">' + esc(N(u).d) + '</a>' : '<span>' + esc(u) + '</span>')).join('') + '</div>' : '')
            + '</li>').join('') + '</ol></div>';
      }).join('');
    typeset(box, {});
  }
  async function fillLib(p) {
    const n = N(p.i), e = (await libEntry(n)) || {};
    let html = head(n, p, '<h2><code>' + esc(n.d) + '</code></h2>');
    html += '<div class="stmt k-B">' + (e.says ? '<p>' + texOr(e, 'says', e.says) + '</p>' : '<p class="note-lead">The catalogue of quoted results has no summary of this declaration; its Lean text is linked below.</p>') + '</div>';
    html += '<p class="note-lead">A declaration of the background library, a unit outside the chapters: the notes quote it by reference and do not read its proof. The descent ends here.</p>';
    if (e.reference || e.known) {
      html += '<section><h3>Literature</h3>' + (e.known ? '<p>' + texOr(e, 'known', e.known) + '</p>' : '') + (e.reference ? '<p>' + texOr(e, 'reference', e.reference)
        + (e.place ? ' <span class="note-lead">(' + esc(e.place) + ')</span>' : '') + '<br>' + findLinks(e.reference) + '</p>' : '')
        + (e.relation ? '<p class="note-lead">How the library’s statement relates to it: ' + texOr(e, 'relation', e.relation) + '</p>' : '')
        + (e.remark ? '<p class="note-lead">' + texOr(e, 'remark', e.remark) + '</p>' : '') + '</section>';
    }
    html += '<section><h3>In the Lean text</h3><div class="lean"><div class="lh"><code>' + esc(e.name || n.d) + '</code><span>' + esc(e.kind || '') + '</span><span>' + esc(e.file || '')
      + (e.lines ? ':' + e.lines[0] + '–' + e.lines[1] : '') + '</span></div><div class="links">' + (e.gh ? '<a href="' + esc(e.gh) + '" target="_blank" rel="noopener">GitHub, pinned commit ↗</a>' : '')
      + (e.src ? '<a href="../' + esc(e.src) + '" target="_blank" rel="noopener">source in the reading site</a>' : '') + '</div></div></section>';
    const up = usedBy[p.i] || [];
    if (up.length) { html += '<details class="more usedby" open><summary>Used by <span class="n">· ' + up.length + '</span></summary>' + rows(up) + '</details>'; }
    html += mine(n);
    p.body.innerHTML = html;
    marks(p.body);
    typesetAll(p.body, null, {});
    bindPane(p, null);
  }

  // ------------------------------------------------------------------ clicks in the panes
  stage.addEventListener('click', (ev) => {
    const paneEl = ev.target.closest('.pane');
    if (!paneEl) { return; }
    const k = +paneEl.style.getPropertyValue('--i');
    const t = ev.target.closest('a.r[data-n], .q[data-i], .uses a[data-i], [data-dk], a.eq, a.ci, a.nl');
    if (!t) { return; }
    if (t.matches('a.eq, a.ci')) { ev.preventDefault(); showCard(t, true); return; }
    if (t.matches('a.nl')) { window.open('../note-' + t.dataset.note + '.html', '_blank', 'noopener'); return; }
    if (t.dataset.dk != null) {
      ev.preventDefault();
      defNode(t, paneEl).then((i) => { if (i != null) { hideCards(); openAt(k + 1, i); } });
      return;
    }
    const i = t.dataset.n != null ? byId.get(t.dataset.n) : +t.dataset.i;
    if (i == null || Number.isNaN(i)) { return; }
    ev.preventDefault();
    hideCards();
    openAt(k + 1, i);
  });
  stage.addEventListener('keydown', (ev) => {
    if (ev.key === 'Enter' && ev.target.matches('.q[data-i]')) { ev.target.click(); }
  });
  function slugAround(elm) {
    const c = elm.closest('.card');
    if (c) { return c.dataset.slug || null; }
    const p = elm.closest('.pane');
    return p ? slugOf(N(+p.dataset.i)) : null;
  }
  async function defNode(t, ctx) {
    const slug = slugAround(ctx || t);
    if (!slug) { return null; }
    const sh = await noteShard(slug);
    const id = (sh.defs || {})[t.dataset.dk];
    return id ? byId.get(id) : null;
  }

  // ------------------------------------------------------------------ previews (a reference's statement, a symbol's definition)
  // A preview opens only when the pointer rests on a symbol or a reference (not while it passes over them), beside
  // the pane that is being read rather than on it, and it closes when the pointer goes elsewhere or anything scrolls.
  // Pin keeps one open; a pinned card can be dragged aside. The Previews button (P) switches them off.
  const cards = [];             // { el, anchor, parent, pane, pinned }
  const TRIG = 'a.r[data-n], .q[data-i], .uses a[data-i], [data-dk], a.eq[data-eq], a.ci[data-cite], .dot2[data-i]';
  const touch = !!(window.matchMedia && window.matchMedia('(hover: none)').matches);
  const dwell = { el: null, x: 0, y: 0, timer: 0 };
  const STILL = 7;               // pixels: a pointer that moves less than this is resting
  const restFor = (t) => (t.matches('.q, .dot2') ? 520 : 300);
  let leaveT = 0, lastDist = Infinity;
  function cancelDwell() { clearTimeout(dwell.timer); dwell.el = null; }
  const loose = () => cards.filter((c) => !c.pinned);
  function distTo(el, x, y) {
    const r = el.getBoundingClientRect();
    return Math.hypot(Math.max(r.left - x, 0, x - r.right), Math.max(r.top - y, 0, y - r.bottom));
  }
  doc.addEventListener('pointermove', (ev) => {
    if (touch || (ev.pointerType && ev.pointerType !== 'mouse')) { return; }
    const x = ev.clientX, y = ev.clientY;
    const tgt = ev.target && ev.target.closest ? ev.target : null;
    const inCard = tgt && tgt.closest('.card');
    const t = tgt && tgt.closest(TRIG);
    const own = t && cards.find((c) => c.anchor === t);
    if (inCard || own) { clearTimeout(leaveT); leaveT = 0; lastDist = 0; }
    if (t && !own && prefs.previews) {
      if (dwell.el !== t || Math.hypot(x - dwell.x, y - dwell.y) > STILL) {
        clearTimeout(dwell.timer);
        dwell.el = t; dwell.x = x; dwell.y = y;
        prefetch(t);
        dwell.timer = setTimeout(() => { if (dwell.el === t && t.isConnected && t.matches(':hover')) { showCard(t); } }, restFor(t));
      }
    } else if (!t) { cancelDwell(); }
    if (!inCard && !own) {
      const top = loose().pop();
      if (top) {                 // leaving the anchor: the card stays while the pointer travels towards it
        const d = distTo(top.el, x, y);
        if (d < lastDist - 0.5) { clearTimeout(leaveT); leaveT = setTimeout(hideLoose, 450); } else if (!leaveT || d > lastDist + 0.5) { clearTimeout(leaveT); leaveT = setTimeout(hideLoose, 170); }
        lastDist = d;
      }
    }
  }, { passive: true });
  doc.addEventListener('pointerleave', () => { cancelDwell(); hideCards(); });
  window.addEventListener('blur', () => { cancelDwell(); hideCards(); });
  doc.addEventListener('pointerdown', (ev) => { if (!(ev.target.closest && ev.target.closest('.card'))) { hideCards(); } }, true);
  doc.addEventListener('scroll', (ev) => {
    if (ev.target && ev.target.closest && ev.target.closest('.card')) { return; }
    cancelDwell();
    if (loose().length) { hideCards(); }
    if (ev.target === stage) { navSoon(); }
  }, { capture: true, passive: true });
  let fitT = 0;
  const fitSoon = () => { clearTimeout(fitT); fitT = setTimeout(() => fitWide($('#panes')), 150); };
  window.addEventListener('resize', () => { hideCards(); navSoon(); fitSoon(); });
  if (doc.fonts && doc.fonts.ready) { doc.fonts.ready.then(fitSoon); }      // the widths change once KaTeX's fonts are in
  function keepSet() {         // the hovered cards, the cards whose anchors are hovered, and the cards they hang from
    const keep = new Set();
    cards.forEach((c) => { if (c.el.matches(':hover') || (c.anchor && c.anchor.isConnected && c.anchor.matches(':hover'))) { for (let x = c; x; x = x.parent) { keep.add(x); } } });
    return keep;
  }
  function hideLoose() {
    leaveT = 0; lastDist = Infinity;
    const keep = keepSet();
    for (let k = cards.length - 1; k >= 0; k--) { if (!cards[k].pinned && !keep.has(cards[k])) { drop(k); } }
  }
  function drop(k) {
    const c = cards[k];
    cards.splice(k, 1);
    if (c.anchor && !cards.some((x) => x.anchor === c.anchor)) { c.anchor.classList.remove('anchored'); }
    c.el.classList.remove('show');
    setTimeout(() => c.el.remove(), reduced ? 0 : 160);
  }
  function hideCards(all) { cancelDwell(); clearTimeout(leaveT); leaveT = 0; lastDist = Infinity; for (let k = cards.length - 1; k >= 0; k--) { if (all || !cards[k].pinned) { drop(k); } } }
  function closeTop() { const c = loose().pop() || cards[cards.length - 1]; if (c) { drop(cards.indexOf(c)); return true; } return false; }
  const PIN = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M9.6 2.2l4.2 4.2-1.6.6-2.4 2.4.3 3-1 1-2.6-2.6-3.4 3.4-.9-.1-.1-.9 3.4-3.4L2.9 7.2l1-1 3 .3 2.4-2.4z" fill="currentColor"/></svg>';
  async function showCard(t, pin) {
    const parentEl = t.closest('.card');
    const parent = parentEl ? cards.find((c) => c.el === parentEl) || null : null;
    const chain = new Set();
    for (let x = parent; x; x = x.parent) { chain.add(x); }
    for (let k = cards.length - 1; k >= 0; k--) { if (!cards[k].pinned && !chain.has(cards[k])) { drop(k); } }
    let slug = null, html = '', i = null;
    if (t.matches('a.eq[data-eq]')) {
      const [s, lab] = splitId(t.dataset.eq);
      slug = s;
      const sh = await noteShard(s), eq = (sh.eq || {})[lab];
      html = '<div class="ch">Equation ' + esc(eq ? eq[0] : '') + '</div>' + (eq ? '<div class="dm">' + esc(eq[1]) + '</div>' : '<p class="note-lead">Not found.</p>');
    } else if (t.matches('a.ci[data-cite]')) {
      slug = slugAround(t);
      const sh = slug ? await noteShard(slug) : {};
      const bib = (sh.bib || {})[t.dataset.cite];
      html = '<div class="ch">Literature</div>' + (bib ? bib + '<p>' + findLinks(h('div', null, bib).textContent) + '</p>' : '<p class="note-lead">' + esc(t.dataset.cite) + '</p>');
    } else {
      if (t.dataset.dk != null) {
        i = await defNode(t);
        if (i == null) {
          slug = slugAround(t);
          html = '<div class="ch">Defined in the artifact</div><p>The notation of <code>' + esc(t.dataset.dk) + '</code>; its definition is in another unit.</p>';
        }
      } else {
        i = t.dataset.n != null ? byId.get(t.dataset.n) : +t.dataset.i;
      }
      if (i != null) { const r = await cardNode(i, t); html = r.html; slug = r.slug; }
    }
    if (!html || !t.isConnected) { return; }
    if (!pin && (!prefs.previews || !t.matches(':hover'))) { return; }
    if (cards.some((c) => c.anchor === t)) { return; }
    const el = h('div', 'card' + (pin ? ' pinned' : ''));
    el.setAttribute('role', pin ? 'dialog' : 'tooltip');
    el.innerHTML = '<div class="ctools"><button class="cpin" type="button" title="Pin: keep this card open" aria-label="Pin this card" aria-pressed="' + !!pin + '">' + PIN + '</button>'
      + '<button class="cx" type="button" title="Close (Esc)" aria-label="Close this card">×</button></div>' + html;
    if (slug) { el.dataset.slug = slug; }
    el.style.visibility = 'hidden';
    doc.body.appendChild(el);
    const c = { el, anchor: t, parent, pane: t.closest('.pane') || (parent && parent.pane) || null, pinned: !!pin, i };
    cards.push(c);
    await typesetFor(el, slug);
    if (!el.isConnected) { return; }
    marks(el);
    place(el, t);
    el.style.visibility = '';
    t.classList.add('anchored');
    requestAnimationFrame(() => el.classList.add('show'));
  }
  function visibleRect(el) {   // the part of a pane that the next pane does not cover
    const r = el.getBoundingClientRect();
    let right = r.right;
    if (el.classList.contains('pane')) {
      const k = +el.style.getPropertyValue('--i');
      if (panes[k + 1]) { right = Math.min(right, panes[k + 1].el.getBoundingClientRect().left); }
    }
    return { left: r.left, right, top: r.top, bottom: r.bottom };
  }
  function place(el, t) {
    const vw = window.innerWidth, vh = window.innerHeight, gap = 14;
    const top0 = ($('.bar') ? $('.bar').getBoundingClientRect().bottom : 0) + 8;
    const r = t.getBoundingClientRect();
    const zoneEl = t.closest('.card') || t.closest('.pane') || t.closest('.sheet');
    const z = zoneEl ? visibleRect(zoneEl) : { left: r.left, right: r.right };
    const want = Math.min(496, vw - 24);
    const room = { r: vw - 8 - (z.right + gap), l: z.left - gap - 8 };
    let side = room.r >= 300 ? 'r' : room.l >= 300 ? 'l' : '';
    const w = side ? Math.min(want, room[side]) : want;
    el.style.width = w + 'px';
    el.style.maxHeight = '';
    let x, y;
    if (side) {                                  // beside the pane (or the card) the reader is in, level with the anchor
      x = side === 'r' ? z.right + gap : z.left - gap - w;
      const hh = el.offsetHeight;
      y = Math.max(top0, Math.min(r.top - 18, vh - hh - 10));
    } else {                                     // no room beside it: below or above the anchor's line, never on it
      const below = vh - 10 - (r.bottom + 10), above = r.top - 10 - top0;
      side = below >= el.offsetHeight || below >= above ? 'b' : 't';
      el.style.maxHeight = Math.max(160, side === 'b' ? below : above) + 'px';
      const hh = el.offsetHeight;
      x = Math.min(Math.max(8, r.left - 12), vw - w - 8);
      y = side === 'b' ? r.bottom + 10 : Math.max(top0, r.top - 10 - hh);
    }
    el.style.left = Math.round(x) + 'px';
    el.style.top = Math.round(y) + 'px';
    el.dataset.side = side;
    el.style.setProperty('--beak', Math.round(Math.min(Math.max(16, r.top + r.height / 2 - y), el.offsetHeight - 16)) + 'px');
  }
  function splitId(s) { const k = s.indexOf('/'); return [s.slice(0, k), s.slice(k + 1)]; }
  async function cardNode(i, t) {
    const via = N(i);
    i = target(i);
    const n = N(i);
    const nt = noteOf(n);
    let html = '<div class="ch">' + chip(n) + fieldTag(n) + '<span>' + (isLib(n) ? 'Library · ' + esc(CLASS[n.c] || 'declaration') : esc(KIND[n.k] || '') + (nt ? ' · ' + esc(nt.title) : '')) + '</span></div>';
    let slug = null;
    if (isLib(n)) {
      const e = (await libEntry(n)) || {};
      html += '<div class="ct"><code>' + esc(n.d) + '</code></div>' + (e.says ? '<div class="stmt k-B"><p>' + texOr(e, 'says', e.says) + '</p></div>' : '')
        + (e.reference ? '<p class="note-lead">' + texOr(e, 'reference', e.reference) + (e.place ? ' (' + esc(e.place) + ')' : '') + '</p>' : '');
    } else {
      slug = slugOf(n);
      const sh = await noteShard(slug), it = sh.items[labelOf(n)] || {};
      html += '<div class="ct">' + esc(n.d) + (it.ti ? ' <span class="ttl">(' + it.ti + ')</span>' : '') + '</div>';
      if (via.k === 'I' && via !== n) { html += '<p class="note-lead">' + esc(via.d) + ' of ' + esc(noteOf(via).title) + ', proved here:</p>'; }
      html += '<div class="stmt k-' + n.k + '">' + (it.st || '') + '</div>';
    }
    html += '<div class="cf"><span>' + (store.dug[n.id] ? 'digested' : store.seen[n.id] ? 'opened before' : n.L == null ? 'not on the way down from the theorem' : 'layer ' + n.L) + '</span>'
      + (t.closest('.pane') && +t.closest('.pane').dataset.i === i ? '' : '<button class="open" type="button">Open beside →</button>') + '</div>';
    return { html, slug };
  }
  function openFromCard(c, i) {
    const k = c.pane && c.pane.isConnected ? +c.pane.style.getPropertyValue('--i') : panes.length - 1;
    const fromSheet = !c.pane;
    hideCards();
    if (fromSheet && ov) { closeOverlay(); goTo(i); return; }
    openAt(k + 1, i);
  }
  doc.addEventListener('click', async (ev) => {      // inside a card: pin, close, open beside, or follow a reference
    const cardEl = ev.target.closest && ev.target.closest('.card');
    if (!cardEl) { return; }
    const c = cards.find((x) => x.el === cardEl);
    if (!c) { return; }
    if (ev.target.closest('.cx')) { drop(cards.indexOf(c)); return; }
    if (ev.target.closest('.cpin')) {
      c.pinned = !c.pinned;
      cardEl.classList.toggle('pinned', c.pinned);
      cardEl.setAttribute('role', c.pinned ? 'dialog' : 'tooltip');
      cardEl.querySelector('.cpin').setAttribute('aria-pressed', String(c.pinned));
      if (c.pinned) { toast('Pinned: the card stays until you close it. Drag it by its top line.'); }
      return;
    }
    if (ev.target.closest('.open')) { if (c.i != null) { openFromCard(c, c.i); } return; }
    const t = ev.target.closest('a.r[data-n], .uses a[data-i], [data-dk], a.eq[data-eq], a.ci[data-cite]');
    if (!t) { return; }
    ev.preventDefault();
    if (t.matches('a.eq, a.ci')) { showCard(t, true); return; }
    const i = t.dataset.dk != null ? await defNode(t, cardEl) : t.dataset.n != null ? byId.get(t.dataset.n) : +t.dataset.i;
    if (i != null && !Number.isNaN(i)) { openFromCard(c, i); }
  });
  doc.addEventListener('pointerdown', (ev) => {      // a pinned card is dragged by its top line
    const ch = ev.target.closest && ev.target.closest('.card.pinned .ch');
    if (!ch || ev.button !== 0 || ev.target.closest('button, a')) { return; }
    const el = ch.closest('.card'), r = el.getBoundingClientRect(), dx = ev.clientX - r.left, dy = ev.clientY - r.top;
    ev.preventDefault();
    el.classList.add('drag');
    const mv = (e) => {
      el.style.left = Math.max(0, Math.min(window.innerWidth - 60, e.clientX - dx)) + 'px';
      el.style.top = Math.max(0, Math.min(window.innerHeight - 40, e.clientY - dy)) + 'px';
    };
    const up = () => { el.classList.remove('drag'); doc.removeEventListener('pointermove', mv); doc.removeEventListener('pointerup', up); };
    doc.addEventListener('pointermove', mv);
    doc.addEventListener('pointerup', up);
  });

  // ------------------------------------------------------------------ the bar: navigation, previews, link; a short message
  let toastT = 0;
  function toast(msg) {
    let t = $('#toast');
    if (!t) { t = h('div', 'toast'); t.id = 'toast'; t.setAttribute('role', 'status'); t.setAttribute('aria-live', 'polite'); doc.body.appendChild(t); }
    t.textContent = msg;
    t.classList.add('show');
    clearTimeout(toastT);
    toastT = setTimeout(() => t.classList.remove('show'), 2200);
  }
  let navT = 0;
  function navSoon() { if (!navT) { navT = requestAnimationFrame(() => { navT = 0; navState(); }); } }
  function navState() {
    const set = (id, on) => { const b = $(id); if (b) { b.disabled = !on; } };
    set('#backbtn', hix > 0);
    set('#fwdbtn', hix < hmax);
    set('#homebtn', !!G && !(panes.length === 1 && panes[0].i === G.root));
    set('#prevbtn', stage.scrollLeft > 2);
    set('#nextbtn', panes.length > 0 && stage.scrollLeft < leftFor(panes.length - 1) - 2);
  }
  function setPreviews(on) {
    prefs.previews = !!on;
    savePrefs();
    const b = $('#prevwbtn');
    if (b) { b.setAttribute('aria-pressed', String(prefs.previews)); const s = b.querySelector('.st'); if (s) { s.textContent = prefs.previews ? 'on' : 'off'; } }
    if (!prefs.previews) { hideCards(); }
  }
  function copyLink() {
    const url = location.href;
    const done = () => toast('Link to this path copied');
    const fallback = () => {
      const ta = h('textarea');
      ta.value = url;
      ta.setAttribute('readonly', '');
      ta.style.cssText = 'position:fixed;left:-999px;top:0;opacity:0';
      doc.body.appendChild(ta);
      ta.select();
      try { doc.execCommand('copy'); done(); } catch (e) { toast(url); }
      ta.remove();
    };
    if (navigator.clipboard && window.isSecureContext) { navigator.clipboard.writeText(url).then(done, fallback); } else { fallback(); }
  }

  // ------------------------------------------------------------------ overlays: find, map, my notes, help
  let ov = null;
  function overlay(cls, title, tools) {
    closeOverlay();
    ov = h('div', 'ov ' + cls);
    ov.innerHTML = '<div class="sheet" role="dialog" aria-modal="true" aria-label="' + esc(title) + '"><header>' + (tools || '<h2>' + esc(title) + '</h2>')
      + '<button class="ghost x" type="button" aria-label="Close">Close <kbd>Esc</kbd></button></header><div class="body"></div></div>';
    ov.addEventListener('click', (ev) => { if (ev.target === ov || ev.target.closest('.x')) { closeOverlay(); } });
    doc.body.appendChild(ov);
    return ov.querySelector('.body');
  }
  function closeOverlay() { if (ov) { ov.remove(); ov = null; hideCards(); } }

  let searchIx = null;
  function plain(s) { return String(s || '').replace(/\$[^$]*\$/g, ' ').replace(/\\[A-Za-z]+/g, ' ').replace(/[{}~]/g, ' ').toLowerCase(); }
  function openFind() {
    const body = overlay('find', 'Find a result', '<input type="search" placeholder="A name, a number or words of a title: “Lemma 4.2”, “seesaw”, “Landau”" aria-label="Find a result">');
    const input = ov.querySelector('input');
    if (!searchIx) {
      searchIx = G.nodes.map((n) => (n.d + ' ' + plain(n.t) + ' ' + (noteOf(n) ? noteOf(n).title : '') + ' ' + (isLib(n) ? 'library ' + n.id : '')).toLowerCase());
    }
    let sel = 0, hits = [];
    const run = () => {
      const q = input.value.trim().toLowerCase();
      if (!q) {
        hits = [G.root].concat(G.nodes.map((n, i) => i).filter((i) => N(i).L === 1 || N(i).L === 2));
      } else {
        const toks = q.split(/\s+/);
        hits = [];
        G.nodes.forEach((n, i) => { if (n.k !== 'I' && toks.every((t) => searchIx[i].includes(t))) { hits.push(i); } });
        const exact = (i) => (N(i).d.toLowerCase() === q ? 0 : 1);
        const prefix = (i) => (N(i).d.toLowerCase().startsWith(q) ? 0 : 1);
        hits.sort((a, b) => exact(a) - exact(b) || isLib(N(a)) - isLib(N(b)) || prefix(a) - prefix(b)
          || (N(a).L == null) - (N(b).L == null) || (N(a).L || 0) - (N(b).L || 0));
        hits = hits.slice(0, 60);
      }
      sel = 0;
      body.innerHTML = hits.length ? rows(hits) : '<p class="empty">Nothing found.</p>';
      body.querySelectorAll('.q').forEach((q2, k) => q2.classList.toggle('sel', k === sel));
      marks(body);
      typesetAll(body, null, null);
      libSays(body);
    };
    input.addEventListener('input', run);
    input.addEventListener('keydown', (ev) => {
      const list = body.querySelectorAll('.q');
      if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') {
        ev.preventDefault();
        sel = Math.max(0, Math.min(list.length - 1, sel + (ev.key === 'ArrowDown' ? 1 : -1)));
        list.forEach((q2, k) => q2.classList.toggle('sel', k === sel));
        if (list[sel]) { list[sel].scrollIntoView({ block: 'nearest' }); }
      } else if (ev.key === 'Enter' && list[sel]) { ev.preventDefault(); const i = +list[sel].dataset.i; closeOverlay(); goTo(i); }
    });
    body.addEventListener('click', (ev) => { const q2 = ev.target.closest('.q[data-i]'); if (q2) { closeOverlay(); goTo(+q2.dataset.i); } });
    run();
    input.focus();
  }

  function openMap(L) {
    const body = overlay('map', 'The map of the descent');
    const path = new Set(panes.map((p) => p.i));
    const byLayer = G.counts.map(() => []);
    G.nodes.forEach((n, i) => { if (n.L != null) { byLayer[n.L].push(i); } });
    const fields = G.fields || [];
    const inField = fields.map(() => 0);
    G.nodes.forEach((n) => { if (n.L != null && n.fd != null) { inField[n.fd] += 1; } });
    const fk = (n) => (n.fd == null ? fields.length : n.fd);
    let html = '<div class="mlegend">';
    if (fields.length) {
      html += '<div class="mfields">' + fields.map((f, k) => '<span class="mf" title="' + esc(f.msc ? 'MSC ' + f.msc : '') + '"><i style="background:' + fieldColor(k) + '"></i>'
        + esc(f.name) + ' <em>' + inField[k].toLocaleString('en') + '</em></span>').join('') + '</div>';
    }
    html += '<div class="mstates"><span><i class="dot2 demo"></i>not opened yet</span><span><i class="dot2 demo seen"></i>opened</span>'
      + '<span><i class="dot2 demo dug"></i>digested</span><span><i class="dot2 demo seen path"></i>open now</span>'
      + '<span><i class="dot2 demo lib seen"></i>library result</span><span>Within a layer the results are grouped by field. '
      + 'Rest the pointer on a point for its statement; click it to go down to it.</span></div></div>';
    byLayer.forEach((list, Lk) => {
      list.sort((a, b) => {
        const na = N(a), nb = N(b);
        return (fk(na) - fk(nb)) || (isLib(na) - isLib(nb)) || ((na.n == null ? 999 : na.n) - (nb.n == null ? 999 : nb.n))
          || na.d.localeCompare(nb.d, 'en', { numeric: true });
      });
      let last = null, dots = '';
      list.forEach((i) => {
        const n = N(i), grp = fk(n);
        if (last !== null && grp !== last) { dots += '<span class="sep"></span>'; }
        last = grp;
        dots += '<i class="dot2' + (isLib(n) ? ' lib' : '') + (store.dug[n.id] ? ' dug' : store.seen[n.id] ? ' seen' : '') + (path.has(i) ? ' path' : '')
          + '" style="--fc:' + fieldColor(n.fd) + '" data-i="' + i + '"></i>';
      });
      html += '<div class="mrow" data-l="' + Lk + '"><div class="ml"><b>Layer ' + Lk + '</b>' + list.length + (list.length === 1 ? ' result' : ' results') + '</div><div class="dots">' + dots + '</div></div>';
    });
    body.innerHTML = html;
    body.addEventListener('click', (ev) => { const d = ev.target.closest('.dot2[data-i]'); if (d) { closeOverlay(); goTo(+d.dataset.i); } });
    if (L != null) { const r = body.querySelector('.mrow[data-l="' + L + '"]'); if (r) { r.scrollIntoView({ block: 'center' }); } }
  }

  function openNotes() {
    const body = overlay('mynotes', 'My notes');
    const ids = new Set(Object.keys(store.notes).filter((k) => store.notes[k]).concat(Object.keys(store.dug)));
    const list = [...ids].map((id) => byId.get(id)).filter((i) => i != null).sort((a, b) => (N(a).L || 0) - (N(b).L || 0));
    let html = '<div class="acts2"><button class="tb" type="button" data-x="md">Export as Markdown</button><button class="tb" type="button" data-x="json">Export as JSON</button>'
      + '<label class="tb">Import JSON<input type="file" accept="application/json,.json" hidden></label><button class="tb" type="button" data-x="clear">Forget everything</button></div>';
    const ns = Object.keys(store.seen).length, nd = Object.keys(store.dug).length, nn = Object.keys(store.notes).filter((k) => store.notes[k]).length;
    html += '<p class="note-lead">' + ns + (ns === 1 ? ' result' : ' results') + ' opened, ' + nd + ' digested, ' + nn + ' with notes. Everything stays in this browser.</p>';
    html += list.length ? list.map((i) => {
      const n = N(i);
      return '<div class="entry" data-i="' + i + '"><h4>' + (store.dug[n.id] ? '✓ ' : '') + esc(n.d) + (n.t && !isLib(n) ? ' <span class="ttl" data-note="' + esc(slugOf(n)) + '">' + texText(n.t) + '</span>' : '') + '</h4>'
        + '<div class="nb">' + (store.notes[n.id] ? mdText(store.notes[n.id]) : '<p class="note-lead">digested, no note</p>') + '</div></div>';
    }).join('') : '<p class="empty">No notes yet. Every result has a box “My notes” at the end of its pane.</p>';
    body.innerHTML = html;
    body.querySelectorAll('.entry').forEach((e) => typesetFor(e, slugOf(N(+e.dataset.i))));
    body.addEventListener('click', (ev) => {
      const e = ev.target.closest('.entry h4');
      if (e) { const i = +e.parentNode.dataset.i; closeOverlay(); goTo(i); return; }
      const b = ev.target.closest('[data-x]');
      if (!b) { return; }
      if (b.dataset.x === 'md') { download('my-notes.md', exportMd(list), 'text/markdown'); }
      if (b.dataset.x === 'json') { download('my-notes.json', JSON.stringify(Object.assign({ schema: 'readback/layers-notes/1', artifact: G.artifact }, store), null, 1), 'application/json'); }
      if (b.dataset.x === 'clear') {
        if (b.dataset.armed) { store = { seen: {}, dug: {}, notes: {} }; save(); closeOverlay(); openPath(panes.map((p) => p.i), 'replace'); return; }
        b.dataset.armed = '1';
        b.textContent = 'Click again to forget all marks and notes';
      }
    });
    body.querySelector('input[type=file]').addEventListener('change', (ev) => {
      const f = ev.target.files && ev.target.files[0];
      if (!f) { return; }
      f.text().then((t) => {
        const d = JSON.parse(t);
        ['seen', 'dug', 'notes'].forEach((k) => Object.assign(store[k], d[k] || {}));
        save();
        openNotes();
      }).catch(() => { body.insertAdjacentHTML('afterbegin', '<p class="empty">That file is not an export of these notes.</p>'); });
    });
  }
  function exportMd(list) {
    const lines = ['# My notes on the proof in layers', '', (G.title || '') + ' · ' + (G.artifact.repository || '') + ' @ ' + String(G.artifact.commit || '').slice(0, 7), ''];
    list.forEach((i) => {
      const n = N(i), nt = noteOf(n);
      lines.push('## ' + n.d + (n.t && !isLib(n) ? ' (' + n.t + ')' : '') + (store.dug[n.id] ? ' ✓' : ''), '');
      lines.push('*Layer ' + (n.L == null ? '–' : n.L) + (nt ? ' · ' + nt.title : ' · library') + '*', '');
      if (store.notes[n.id]) { lines.push(store.notes[n.id].trim(), ''); }
    });
    return lines.join('\n');
  }
  function download(name, text, type) {
    const a = h('a');
    a.href = URL.createObjectURL(new Blob([text], { type }));
    a.download = name;
    doc.body.appendChild(a);
    a.click();
    setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 500);
  }
  function openHelp() {
    const body = overlay('help', 'How to read the proof in layers');
    body.innerHTML = '<p>The first pane is the final theorem. Under its proof are the results that the proof quotes; click one and it opens beside, '
      + 'one layer deeper, or press <b>Go deeper</b> for the next one you have not opened. The panes stack to the left as you go down; click a '
      + 'narrow strip to come back to it. The gauge on the left shows the ' + G.counts.length + ' layers, how many results each has, and (in gold) '
      + 'how many of them you have opened.</p>'
      + '<p>Rest the pointer on a symbol to see its definition, or on a reference to see its statement. The preview opens beside the pane you '
      + 'are reading and closes when you move on; <b>Pin</b> keeps it open, and a pinned card can be dragged by its top line. '
      + '<b>Previews</b> in the bar switches them off.</p>'
      + '<p>A layer is the length of the shortest chain of quotations from the theorem down to a result. “Quoted” means that the note’s proof '
      + 'names it, or that the formal proof uses it; the second list of each pane shows what only the formal proof uses. Definitions are not '
      + 'layers: rest on a symbol to see its definition. The results of the background library (the units outside the chapters) end the '
      + 'descent: the notes quote them by reference.</p>'
      + '<dl><dt><kbd>/</kbd></dt><dd>find a result by name, number or title</dd><dt><kbd>M</kbd></dt><dd>the map of all layers</dd>'
      + '<dt><kbd>G</kbd></dt><dd>go deeper from the last pane</dd><dt><kbd>←</kbd> <kbd>→</kbd></dt><dd>the previous or next pane</dd>'
      + '<dt><kbd>Alt</kbd> <kbd>←</kbd> <kbd>→</kbd></dt><dd>back and forward along your path</dd><dt><kbd>Home</kbd></dt><dd>back to the theorem</dd>'
      + '<dt><kbd>P</kbd></dt><dd>previews on hover on or off</dd><dt><kbd>D</kbd></dt><dd>mark the last pane digested</dd>'
      + '<dt><kbd>Esc</kbd></dt><dd>close a card or a sheet</dd></dl>'
      + '<p>The statements and proofs are those of the notes, which read the Lean text back into mathematics; every statement is tied to its Lean '
      + 'declaration (the “Lean” part of each pane), and the structured proofs show the formal proofs step by step. <b>Link</b> copies the address '
      + 'of the path you have open, so that someone else can follow it.</p>';
  }

  // ------------------------------------------------------------------ keys, history, start
  doc.addEventListener('keydown', (ev) => {
    const typing = ev.target.closest && ev.target.closest('input, textarea, [contenteditable]');
    if (ev.key === 'Escape') { if (!closeTop()) { closeOverlay(); } return; }
    if (typing) { return; }
    if (ev.key === '/' || ((ev.metaKey || ev.ctrlKey) && ev.key.toLowerCase() === 'k')) { ev.preventDefault(); openFind(); return; }
    if (ev.metaKey || ev.ctrlKey || ev.altKey || ov) { return; }
    const k = ev.key;
    if (k === 'm' || k === 'M') { openMap(); } else if (k === '?') { openHelp(); } else if (k === 'd' || k === 'D') { if (panes.length) { toggleDug(panes[panes.length - 1].i); } } else if (k === 'g' || k === 'G') { deeper(panes[panes.length - 1]); } else if (k === 'p' || k === 'P') {
      setPreviews(!prefs.previews);
      toast(prefs.previews ? 'Previews on: rest the pointer on a symbol or a reference' : 'Previews off: a click still opens a result beside');
    } else if (k === 'Home') { ev.preventDefault(); goHome(); } else if (k === 'ArrowRight') { ev.preventDefault(); nextPane(); } else if (k === 'ArrowLeft') { ev.preventDefault(); prevPane(); }
  });
  window.addEventListener('popstate', (ev) => { hix = (ev.state && ev.state.ix) || 0; route(); });
  function route() {
    const m = /#p=([^&]*)/.exec(location.hash);
    const list = m ? m[1].split(',').map((s) => byId.get(decodeURIComponent(s))).filter((i) => i != null) : [];
    if (!list.length) { list.push(G.root); }
    openPath(list, 'replace');
  }
  function stamp() {
    fetch('../stamp.json', { cache: 'no-cache' }).then((r) => (r.ok ? r.json() : null)).then((d) => {
      if (!d || d.edition == null) { return; }
      const box = $('#stamp');
      box.innerHTML = (d.editions_url ? '<a href="' + esc(d.editions_url) + '">Edition ' + esc(d.edition) + '</a>' : 'Edition ' + esc(d.edition))
        + (d.commit ? ' · <a href="' + esc(d.commit_url || '#') + '">' + esc(String(d.commit).slice(0, 7)) + '</a>' : '');
    }).catch(() => {});
  }
  window.__layers = {                // for tests and for recordings
    card: (sel) => showCard(doc.querySelector(sel), true), open: (id) => goTo(byId.get(id)),
    deeper: () => deeper(panes[panes.length - 1]), previews: (on) => setPreviews(on), home: goHome,
    left: () => stage.scrollLeft, leftFor: (k) => leftFor(k), cards: () => cards.map((c) => ({ pinned: c.pinned, side: c.el.dataset.side })),
  };
  const bind = (id, f) => { const b = $(id); if (b) { b.addEventListener('click', f); } };
  bind('#findbtn', openFind);
  bind('#mapbtn', () => openMap());
  bind('#notesbtn', openNotes);
  bind('#helpbtn', openHelp);
  bind('#backbtn', () => { if (hix > 0) { history.back(); } });
  bind('#fwdbtn', () => { if (hix < hmax) { history.forward(); } });
  bind('#homebtn', goHome);
  bind('#prevbtn', prevPane);
  bind('#nextbtn', nextPane);
  bind('#prevwbtn', () => setPreviews(!prefs.previews));
  bind('#linkbtn', copyLink);
  setPreviews(prefs.previews);

  getJSON('data/graph.json').then((g) => {
    G = g;
    G.nodes.forEach((n, i) => byId.set(n.id, i));
    usedBy = G.nodes.map(() => []);
    G.nodes.forEach((n, i) => { for (const j of (n.u || []).concat(n.f || [])) { if (j !== i && !usedBy[j].includes(i)) { usedBy[j].push(i); } } });
    usedBy.forEach((l) => l.sort((a, b) => (N(a).L == null) - (N(b).L == null) || (N(a).L || 0) - (N(b).L || 0)));
    KEY = 'rb-layers:' + String((G.artifact || {}).commit || 'local').slice(0, 12);
    store = Object.assign({ seen: {}, dug: {}, notes: {} }, loadStore());
    hix = hmax = (history.state && history.state.ix) || 0;
    const sub = $('#sub');
    sub.textContent = (G.artifact.repository || '') + (G.artifact.edition ? ' · ' + G.artifact.edition : '') + ' · ' + G.counts.length + ' layers';
    buildGauge();
    counts();
    stamp();
    if (window.katex) { route(); } else { window.addEventListener('load', route, { once: true }); }
  }).catch((err) => {
    stage.innerHTML = '<p style="padding:2rem;font-family:var(--sans)">The data of this page could not be loaded (' + esc(err.message) + '). Serve the site over http, for example with <code>sh serve.sh</code> in its folder.</p>';
  });
})();
