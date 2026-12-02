// Render every formula of the proof in layers with KaTeX, as the page does: the note's own macros, \htmlData
// trusted, throwOnError. Input on standard input: {"notes": {slug: {"macros": {...}, "math": [[key, tex, display]]}}}.
// Output: {"checked": N, "failed": M, "errors": [[slug, key, message, tex], ...]} (the first 400 failures).
// KaTeX is the vendored copy beside this file (vendor/katex/katex.min.js), or the module named by KATEX_MODULE.
const path = require("path");
let katex;
try {
  katex = require(process.env.KATEX_MODULE || path.join(__dirname, "vendor", "katex", "katex.min.js"));
} catch (e) {
  process.stderr.write("katex is not available: " + String(e.message).split("\n")[0] + "\n");
  process.exit(3);
}
let input = "";
process.stdin.on("data", (c) => (input += c));
process.stdin.on("end", () => {
  const payload = JSON.parse(input);
  let checked = 0, failed = 0;
  const errors = [];
  const trust = (ctx) => ctx.command === "\\htmlData";
  for (const [slug, note] of Object.entries(payload.notes)) {
    for (const [key, tex, display] of note.math) {
      checked++;
      try {
        katex.renderToString(tex, { throwOnError: true, displayMode: !!display, strict: "ignore", trust,
                                    macros: Object.assign({}, note.macros) });
      } catch (e) {
        failed++;
        if (errors.length < 400) errors.push([slug, key, String(e.message).slice(0, 240), tex.slice(0, 240)]);
      }
    }
  }
  process.stdout.write(JSON.stringify({ checked, failed, errors }));
});
