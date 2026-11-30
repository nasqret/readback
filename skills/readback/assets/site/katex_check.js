// Render every math span of the strings given on standard input (a JSON array of [key, string]) with KaTeX,
// throwOnError, and print a JSON array of [key, error, tex] for the spans that fail. Used by claims_overlay.py.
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
  const items = JSON.parse(input);
  const errors = [];
  for (const [key, s] of items) {
    // $$…$$ first, then $…$; a backslash-escaped \$ is not a delimiter
    const re = /\$\$([\s\S]+?)\$\$|(?<!\\)\$((?:\\\$|[^$])+?)(?<!\\)\$/g;
    let m;
    while ((m = re.exec(s)) !== null) {
      const display = m[1] !== undefined;
      const tex = display ? m[1] : m[2];
      try {
        katex.renderToString(tex, { throwOnError: true, displayMode: display, strict: "ignore" });
      } catch (e) {
        errors.push([key, String(e.message).slice(0, 300), tex.slice(0, 200)]);
      }
    }
    const dollars = (s.replace(/\\\$/g, "").match(/\$/g) || []).length;
    if (dollars % 2 !== 0) errors.push([key, "unbalanced $ delimiters", s.slice(0, 200)]);
    const ticks = (s.match(/`/g) || []).length;
    if (ticks % 2 !== 0) errors.push([key, "unbalanced backticks", s.slice(0, 200)]);
  }
  process.stdout.write(JSON.stringify(errors));
});
