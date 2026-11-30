// A screenshot of a page over the Chrome DevTools protocol: node (22 or later, with its global WebSocket) and Chrome.
//
//   node cdp-shot.mjs --chrome PATH --url URL --out FILE [--width 1500] [--height 950] [--scale 2] [--wait 2500]
//                     [--eval 'JS to run after the page has loaded'] [--ready 'JS that becomes true']
//                     [--format webp|png|jpeg] [--quality 85]
//
// Starts Chrome headless with a throw-away profile and a free debugging port, opens the URL, sets the size and the
// device scale factor, waits (--wait milliseconds, and until --ready is true, at most 20 s), runs --eval, waits again,
// and writes the screenshot. Prints one line of JSON: {"title", "width", "height", "bytes", "format"}.
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const a = {};
for (let i = 2; i < process.argv.length; i += 2) { a[process.argv[i].replace(/^--/, '')] = process.argv[i + 1]; }
const W = +(a.width || 1500), H = +(a.height || 950), SCALE = +(a.scale || 2), WAIT = +(a.wait || 2500);
const FORMAT = a.format || 'webp';
if (typeof WebSocket !== 'function') { console.error('this node has no global WebSocket (use node 22 or later)'); process.exit(3); }
if (!a.chrome || !a.url || !a.out) { console.error('--chrome, --url and --out are needed'); process.exit(2); }

const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'rb-chrome-'));
const chrome = spawn(a.chrome, ['--headless=new', '--disable-gpu', '--hide-scrollbars', '--no-first-run',
  '--no-default-browser-check', '--remote-debugging-port=0', `--user-data-dir=${profile}`, `--window-size=${W},${H}`, 'about:blank'],
  { stdio: 'ignore' });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
function cleanup() { try { chrome.kill('SIGKILL'); } catch (e) { /* gone */ } try { fs.rmSync(profile, { recursive: true, force: true }); } catch (e) { /* busy */ } }
process.on('exit', cleanup);

async function port() {
  for (let i = 0; i < 100; i++) {
    try { return +fs.readFileSync(path.join(profile, 'DevToolsActivePort'), 'utf8').split('\n')[0]; } catch (e) { await sleep(100); }
  }
  throw new Error('Chrome did not start');
}

(async () => {
  const p = await port();
  let target = null;
  for (let i = 0; i < 50 && !target; i++) {
    try { target = (await (await fetch(`http://127.0.0.1:${p}/json/list`)).json()).find((t) => t.type === 'page'); } catch (e) { /* not yet */ }
    if (!target) { await sleep(100); }
  }
  if (!target) { throw new Error('no page target'); }
  const ws = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((res, rej) => { ws.onopen = res; ws.onerror = () => rej(new Error('WebSocket failed')); });
  let id = 0; const pending = new Map(); const waiters = [];
  ws.onmessage = (m) => {
    const d = JSON.parse(m.data);
    if (d.id && pending.has(d.id)) { const [res, rej] = pending.get(d.id); pending.delete(d.id); d.error ? rej(new Error(d.error.message)) : res(d.result); }
    else if (d.method) { waiters.filter((w) => w.m === d.method).forEach((w) => w.r(d.params)); }
  };
  const send = (method, params = {}) => new Promise((res, rej) => { const n = ++id; pending.set(n, [res, rej]); ws.send(JSON.stringify({ id: n, method, params })); });
  const event = (m) => new Promise((r) => waiters.push({ m, r }));
  const evalJs = async (expression) => {
    const r = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
    if (r.exceptionDetails) { throw new Error('eval: ' + (r.exceptionDetails.exception?.description || r.exceptionDetails.text)); }
    return r.result.value;
  };
  await send('Page.enable');
  await send('Emulation.setDeviceMetricsOverride', { width: W, height: H, deviceScaleFactor: SCALE, mobile: false });
  const loaded = event('Page.loadEventFired');
  await send('Page.navigate', { url: a.url });
  await Promise.race([loaded, sleep(30000)]);
  await sleep(WAIT);
  if (a.ready) { for (let i = 0; i < 40; i++) { if (await evalJs(a.ready)) { break; } await sleep(500); } }
  if (a.eval) { await evalJs(a.eval); await sleep(WAIT); }
  const title = await evalJs('document.title');
  const shot = await send('Page.captureScreenshot', { format: FORMAT, quality: +(a.quality || 85), captureBeyondViewport: false });
  const buf = Buffer.from(shot.data, 'base64');
  fs.writeFileSync(a.out, buf);
  console.log(JSON.stringify({ title, width: Math.round(W * SCALE), height: Math.round(H * SCALE), bytes: buf.length, format: FORMAT }));
  try { await send('Browser.close'); } catch (e) { /* closing */ }
  process.exit(0);
})().catch((e) => { console.error(String(e.message || e)); process.exit(1); });
