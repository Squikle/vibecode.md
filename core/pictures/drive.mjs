// The browser side: drives one page with the project's own Playwright and writes raw JSON and pictures that `run.py` reads.
// node drive.mjs <shot | jitter | boxes | overlap | motion | contrast | render> <file with the JSON options>
// Options: url, out, view "1600x1000", gpu, scheme, modules (folders to look for Playwright in), says (the project's
// `.kit/looks.json`), at, most, each, forbid (ports nobody asks), only (of this machine only these ports, a copy's own), limit (seconds). It draws by software unless `gpu`: then a window on the graphics card, for frame times only.
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { BOX_SAMPLER, CARD, INKS, MEASURE, OWN_TOKENS, SCENE_SAMPLER, SCROLLS, TEXTS, WATCH } from "./in_page.mjs";
import { PARTS } from "./parts.mjs";
import { Nothing, Tally, wait, Ways } from "./steps.mjs";

const [cmd, file] = process.argv.slice(2);
const O = JSON.parse(readFileSync(file, "utf8"));
mkdirSync(O.out, { recursive: true });
const { chromium } = (() => {
  for (const dir of O.modules) for (const name of ["playwright", "@playwright/test", "playwright-core"]) {
    if (existsSync(join(dir, "node_modules", name))) return createRequire(join(dir, "package.json"))(name);
  }
  console.error("NO PLAYWRIGHT"); process.exit(4);
})();
// It ends by itself, and the browser with it: when its time is up, and when the program that started it is gone, whose end of
// the pipe closes then.
const leave = (code, why) => { console.error(why); process.exit(code); };
process.stdin.on("error", () => leave(8, "ALONE")).on("close", () => leave(8, "ALONE")).resume();
const HANGS_MS = 30000, LIMIT_MS = (O.limit ?? 900) * 1000;
setTimeout(() => leave(7, `it was not done after ${O.limit ?? 900} s`), LIMIT_MS);
O.until = Date.now() + LIMIT_MS * 0.85;   // the rest is for what must still be written
const tally = O.tally = new Tally();
/** The rules by which the browser finds no way to a port, whoever sends it there: an address, a redirect, a frame, a script. */
const HERE = ["localhost", "*.localhost", "127.0.0.1", "[::1]", "0.0.0.0"], forbid = O.forbid ?? [], only = O.only ?? [];
const barred = () => [   // the first rule that fits holds
  ...forbid.flatMap((p) => ([80, 443].includes(p) ? HERE : ["*"]).map((h) => `MAP ${h}:${p} ~NOTFOUND`)),
  ...only.flatMap((p) => HERE.map((h) => `MAP ${h}:${p} ${h.startsWith("*") ? "localhost" : h}:${p}`)), ...(only.length ? HERE.map((h) => `MAP ${h} ~NOTFOUND`) : [])].join(",");
const kept = (u) => { const p = +(u.port || { "http:": 80, "https:": 443, "ws:": 80, "wss:": 443 }[u.protocol] || 0); return forbid.includes(p) || (only.length > 0 && !only.includes(p) && /^(localhost|.*\.localhost|127\.0\.0\.1|\[::1\]|0\.0\.0\.0)$/.test(u.hostname)); };
const SOFT = ["--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"];
const GPU = [...({ win32: ["--use-angle=d3d11"], darwin: ["--use-angle=metal"] }[process.platform] ?? []), "--enable-gpu", "--ignore-gpu-blocklist"];
const BOXES_MOST = 4000, TEXTS_MOST = 1500, HALVES_MOST = 6, NEVER = "at a port that is never asked";
const says = O.says ?? {}, save = (name, data) => writeFileSync(join(O.out, name), JSON.stringify(data));
/** A picture; the browser fails to take one now and then on a busy machine. */
async function picture(page, opts) {
  for (let left = 2; ; left--) try { return await page.screenshot(opts); } catch (e) { if (!left) throw e; await wait(500); }
}
let own = false;   // a page that this program opens
let led = "";   // where the page itself wanted to go, when that was another address
const file_name = (text) => text.replace(/[^\w+-]+/g, "_").slice(0, 60);

async function launch(view) {
  const [width, height] = (view ?? O.view ?? "1600x1000").split("x").map(Number);
  const browser = await chromium.launch({ headless: !O.gpu, args: [...(O.gpu ? GPU : SOFT), ...(barred() ? [`--host-resolver-rules=${barred()}`] : [])] }).catch((e) => { console.error(/Executable doesn't exist/.test(e.message) ? "NO BROWSER" : e.message); process.exit(5); });
  const context = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: 1, ...(O.scheme ? { colorScheme: O.scheme } : {}) });
  const page = await context.newPage(); page.setDefaultTimeout(15000);
  context.on("page", (p) => { if (p === page || O.quiet) return; if (!own) tally.skip("parts", "a window that the page opened", "closed at once"); p.close().catch(() => {}); });
  page.on("dialog", (d) => { if (d.type() === "beforeunload") return d.accept().catch(() => {}); tally.skip("parts", `${d.type()} '${d.message().slice(0, 40)}'`, "asked by the browser, answered no"); d.dismiss().catch(() => {}); });
  const home = O.url && !O.quiet ? new URL(O.url) : null, same = (u) => u.protocol === "about:" || (u.origin === home.origin && (u.protocol !== "file:" || u.pathname === home.pathname));
  if (home) await page.route("**/*", (r) => r.request().isNavigationRequest() && r.request().frame() === page.mainFrame() && !same(new URL(r.request().url())) ? (led = new URL(r.request().url()).origin, r.abort()) : r.continue());
  context.on("requestfailed", (r) => { const u = new URL(r.url()); if (kept(u) && /NAME_NOT_RESOLVED/.test(r.failure()?.errorText ?? "")) tally.skip("servers", u.origin, NEVER); });
  let asked = 0; setInterval(() => {   // a script that never ends leaves every question open
    if (asked && Date.now() - asked > HANGS_MS) leave(7, "the page does not answer any more: a script of it does not end");
    if (!asked && !page.isClosed()) { asked = Date.now(); page.evaluate("1").catch(() => {}).then(() => { asked = 0; }); }
  }, 1000).unref();
  const ways = new Ways(page, O); await ways.words();
  return { browser, page, ways };
}

/** Whether a real card draws: asked for with --gpu, a machine without one still draws by software. */
async function card(page) { const name = await page.evaluate(CARD); return { card: name, gpu: Boolean(O.gpu) && !/swiftshader|llvmpipe|softpipe|basic render|software|^none$/i.test(name) }; }

/** Every way in turn; one that `go` could not end, or that no time was left for, stays named. */
async function each_way(go) {
  for (const name of O.paths) tally.skip("ways", name, "after the time was up, --limit gives more");
  for (const name of O.paths) if (Date.now() < O.until && await go(name) !== false) tally.looked("ways", name);
}

/** Names each part that scrolls until the way `scroll` was there: a picture further down is no text and would be missed unsaid. */
async function rolls(page) {
  for (const { part, far } of await page.evaluate(SCROLLS).catch(() => [])) if (!tally.of("parts that scroll").left.has(part)) tally.skip("parts that scroll", part, far ? "not scrolled, `--paths scroll` does it" : "sideways, which no way does");
}

/** Each part of the page that scrolls, from its top, half a view at a time: `on.begin(part)`, `on.look(turn)`, `on.end(part)`. */
async function scroll(page, on) {
  const spots = (await page.evaluate(SCROLLS, true)).map((s, i) => ({ ...s, i })).filter((s) => s.far);
  for (const { part } of spots) tally.skip("parts that scroll", part, "past the first 12");
  for (const { i, part, half, far, side } of spots.slice(0, 12)) {
    const to = (top) => page.evaluate(([i, top]) => document.querySelector(`[data-look-scroll="${i}"]`)?.scrollTo({ top, behavior: "instant" }), [i, top]);
    const turns = Math.ceil(far / half); await on.begin?.(part);
    for (let t = 0; t <= Math.min(turns, HALVES_MOST); t++) { await to(t * half); await wait(150); await on.look(`${part} scrolled ${t}/${turns}`); }
    if (turns > HALVES_MOST) tally.skip("parts that scroll", part, `with ${Math.round(far - HALVES_MOST * half)} px left after ${HALVES_MOST} half views`); else if (side) tally.skip("parts that scroll", part, "also sideways, which no way does"); else tally.looked("parts that scroll", part);
    await on.end?.(part); await to(0);
  }
}

// ---- jitter: a drawn scene (jitter) and an ordinary page (boxes), frame by frame

async function jitter() {
  const { browser, page, ways } = await launch(); const out = {};
  await each_way(async (name) => {
    await ways.fresh(); const [x, y] = await ways.middle(); await page.mouse.move(x, y);
    await page.evaluate(SCENE_SAMPLER);
    const mark = (m, t = 0) => page.evaluate(([m, t]) => window.__look.mark(m, t), [m, t]);
    await page.evaluate(() => window.__look.start()); await mark("rest"); await wait(500);
    for (let i = 0; i < (O.times ?? 1); i++) await ways.act(way("jitter", name), { mark });
    const frames = await page.evaluate(() => window.__look.stop());
    await picture(page, { path: join(O.out, `jitter-${name}.png`) });
    const v = await page.evaluate(() => window.__ways.scene().viewport);
    out[name] = { viewport: [v.w, v.h], ...await card(page), frames };
  });
  save("jitter.raw.json", out); await browser.close();
}

const way = (lens, name) => says[lens]?.[name] ?? (() => { throw new Error(`no way '${name}' for ${lens} (${Object.keys(says[lens] ?? {}).join(", ") || "the project names none"})`); })();

async function boxes() {
  const { browser, page, ways } = await launch(); const out = {}; const vp = page.viewportSize(); let shots = 0;
  const count = async () => (tally.all("texts", await page.evaluate(() => window.__see.count()).catch(() => [])), await rolls(page));
  const shoot = async () => { const png = `boxes-${shots++}.png`; await picture(page, { path: join(O.out, png) }); return png; };
  await each_way(async (name) => {
    const steps = [], run = { viewport: [vp.width, vp.height], gpu: false, steps }; out[name] = run; let png = null;
    const begin = async (kind, at = 0) => { await page.evaluate(([k, a]) => { window.__look.start(); window.__look.mark(k, a); }, [kind, at]); await wait(80); };
    const end = async (label, more = {}) => { const got = await page.evaluate(() => window.__look.stop()); if (got.full) tally.skip("boxes", `the last ones, ${name}`, `past the first ${BOXES_MOST}`); await count(); steps.push({ label, before: png, after: await shoot(), frames: got.frames, ...more }); };
    if (name === "load") {
      ways.sound(await page.goto(ways.address(O.at ?? "")));
      own = true; const c = await page.context().newPage(); await c.close(); own = false;   // the script below counts from the next page on
      await page.addInitScript({ content: `(${BOX_SAMPLER})(${BOXES_MOST}); window.__look.start(); window.__look.mark("load");` });
      await page.goto("about:blank"); await page.goto(ways.address(O.at ?? "")); await wait(2500); await ways.something(); await end("load"); Object.assign(run, await card(page)); return;
    }
    await ways.fresh(); Object.assign(run, await card(page)); await page.evaluate(BOX_SAMPLER, BOXES_MOST); const [x, y] = await ways.middle(); await page.mouse.move(x, y); await wait(300); png = await shoot();
    if (name === "rest" && !says.jitter?.rest) { await begin("rest"); await wait(3000); await end("rest"); return; }
    if (name === "scroll" && !says.jitter?.scroll) { await scroll(page, { begin: () => begin("scroll"), look: count, end: (part) => end(`scroll ${part}`) }); return; }
    if (name === "hover" || name === "press") {
      Object.assign(run, await ways.crawl(name, async (label, c) => {
        if (!await page.evaluate(() => Boolean(window.__look))) await page.evaluate(BOX_SAMPLER, BOXES_MOST);
        if (name === "press") png = await shoot();
        await begin(name, await page.evaluate(([x, y]) => window.__look.keyAt(x, y), [c.x, c.y]));
      }, (label, c) => end(label, { box: c.box })));
      return;
    }
    await begin("move"); await ways.act(way("jitter", name), { mark: (m) => page.evaluate((m) => window.__look.mark(m, 0), m) }); await end(name);
  });
  save("boxes.raw.json", out); await browser.close();
}

// ---- overlap: a drawn scene's labels and the page's texts, at rest and on the way

async function overlap() {
  const { browser, page, ways } = await launch(); const frames = []; let n = 0; const more = {};
  const snap = async (phase, step) => {
    const { lines, ...b } = await page.evaluate(TEXTS), parts = await page.evaluate(PARTS), shot = `overlap-${n++}.png`; tally.all("lines of text", lines); if (parts.left) tally.skip("parts", "the last ones", `past the first ${TEXTS_MOST}`);
    await picture(page, { path: join(O.out, shot) }); await ways.blind(); await rolls(page); frames.push({ ms: Date.now(), phase, ...(step ? { step } : {}), shot, ...b, parts });
  };
  await each_way(async (name) => {
    await ways.fresh(); const [x, y] = await ways.middle(); await page.mouse.move(x, y);
    if (says.overlap?.[name]) {   // a way that no longer fits the page is told, and the others are still gone
      try { await ways.act(says.overlap[name], { snap }); return true; } catch (e) { tally.skip("ways", name, String(e.message ?? e).split("\n")[0]); return false; }
    }
    if (name === "rest") return snap("rest");
    if (name === "hover" || name === "press") { await snap("rest"); more[name] = await ways.crawl(name, async () => {}, (label) => snap("rest", label), name === "hover" ? { each: O.each ?? 40, most: O.most ?? 300 } : {}); return true; }
    return name === "scroll" ? scroll(page, { look: (turn) => snap("rest", turn) }) : way("overlap", name);
  });
  const vp = page.viewportSize();
  save("overlap.raw.json", { viewport: [vp.width, vp.height], frames, ...more }); await browser.close();
}

// ---- pictures of named states

/** One control's states, forced, so nothing is pressed for real: rest, hover, press, focus. */
async function states(page, sel, tag) {
  const out = []; const el = await page.$(sel); if (!el) return [{ tag, state: "missing", sel }];
  const cdp = await page.context().newCDPSession(page); await cdp.send("DOM.enable"); await cdp.send("CSS.enable");
  const b = await el.boundingBox(); if (!b) return [{ tag, state: "missing", sel }];
  const clip = { x: Math.max(0, b.x - 8), y: Math.max(0, b.y - 8), width: b.width + 16, height: b.height + 16 };
  await el.evaluate((e) => e.setAttribute("data-look", "1"));
  const { root } = await cdp.send("DOM.getDocument", { depth: 0 }); const { nodeId } = await cdp.send("DOM.querySelector", { nodeId: root.nodeId, selector: "[data-look]" });
  for (const [state, force] of [["rest", []], ["hover", ["hover"]], ["press", ["hover", "active"]], ["focus", ["focus", "focus-visible"]]]) {
    await cdp.send("CSS.forcePseudoState", { nodeId, forcedPseudoClasses: force }); await wait(260);
    const png = `${tag}-${state}.png`; await picture(page, { path: join(O.out, png), clip }); out.push({ tag, state, png, sel });
  }
  await cdp.send("CSS.forcePseudoState", { nodeId, forcedPseudoClasses: [] }); await el.evaluate((e) => e.removeAttribute("data-look"));
  if (await el.evaluate((e) => e.disabled || e.getAttribute("aria-disabled") === "true")) out.push({ tag, state: "off", png: out[0].png, sel });
  return out;
}

const recipe = (r) => (r === "rest" && !says.states?.rest ? [] : r.split("+"));

async function shot() {
  const list = [];
  for (const view of O.views ?? [O.view ?? "1600x1000"]) {
    const { browser, page, ways } = await launch(view);
    for (const r of O.recipes) {
      await ways.fresh();
      if (r.startsWith("states:")) { const got = await states(page, r.slice(7), `states-${view}-${list.length}`); list.push(...got.map((x) => ({ ...x, view }))); if (got[0].state === "missing") tally.skip("states", `${r} ${view}`, "not there or not shown"); continue; }
      await ways.act(recipe(r)); await ways.blind();
      const png = `shot-${list.length + 1}-${file_name(r)}-${view}.png`; await picture(page, { path: join(O.out, png) }); list.push({ recipe: r, view, png });
    }
    await browser.close();
  }
  save("shot.raw.json", list);
}

// ---- motion: every animation of a surface, then a strip of slowed pictures

async function motion() {
  const { browser, page, ways } = await launch(); await ways.fresh(); const own = await page.evaluate(OWN_TOKENS); const anims = [];
  if (!O.open && !says.surfaces?.[O.surface] && ["hover", "press"].includes(O.surface)) {
    let w = null; const more = await ways.crawl(O.surface, async () => { w = page.evaluate(WATCH, 0).catch(() => []); await wait(30); },
      async (label) => { await page.evaluate(() => window.__watched?.()).catch(() => {}); anims.push(...(await w).map((a) => ({ phase: "open", step: label, ...a }))); });
    save("motion.raw.json", { surface: `${O.surface}: every control`, anims, own, strip: [], ...more }); await browser.close(); return;
  }
  const s = says.surfaces?.[O.surface]; const [open, close] = O.open ? [O.open, O.close ?? "key:Escape"] : s ? [s.open, s.close ?? "key:Escape"] : (() => { throw new Error(`no surface '${O.surface}' (${[...Object.keys(says.surfaces ?? {}), "hover", "press"].join(", ")}, or --open and --close)`); })();
  for (const [phase, how] of [["open", open], ["close", close]]) {
    const w = page.evaluate(WATCH, 900); await wait(30); await ways.act(how); anims.push(...(await w).map((a) => ({ phase, ...a })));
  }
  const strip = []; const cdp = await page.context().newCDPSession(page); await cdp.send("Animation.enable");
  const longest = Math.max(100, ...anims.filter((a) => a.phase === "open" && !a.loop).map((a) => a.ms + (a.delay || 0)));
  await cdp.send("Animation.setPlaybackRate", { playbackRate: 0.1 });
  await ways.act(open);
  for (let i = 0; i < 6; i++) { const png = `motion-${file_name(O.surface ?? "custom")}-${i}.png`; await picture(page, { path: join(O.out, png) }); strip.push({ png, at: Math.round((i * longest) / 5) }); await wait((longest * 10) / 5); }
  await cdp.send("Animation.setPlaybackRate", { playbackRate: 1 }); await ways.act(close);
  save("motion.raw.json", { surface: O.surface ?? `${open} / ${close}`, anims, own, strip }); await browser.close();
}

// ---- contrast: the ground measured in the picture, the ink as it is computed or drawn

async function contrast() {
  const { browser, page, ways } = await launch(); await ways.fresh();
  await ways.act(recipe(O.recipe ?? "rest")); await ways.blind();
  const png = "contrast.png"; const buf = await picture(page, { path: join(O.out, png) });
  const got = await page.evaluate(INKS, TEXTS_MOST); tally.all("texts", got.texts);
  const empty = await browser.newPage(); const items = await empty.evaluate(MEASURE, { png: buf.toString("base64"), items: got.items });
  save("contrast.raw.json", { png, items }); await browser.close();
}

/** A page of our own, the contact sheet, as one picture. */
async function render() {
  O.quiet = true; const { browser, page } = await launch("1600x400");
  await page.goto(pathToFileURL(O.html).href); await page.waitForLoadState("load");
  await picture(page, { path: O.png, fullPage: true }); await browser.close();
}

const CMDS = { jitter, boxes, overlap, shot, motion, contrast, render };
if (!CMDS[cmd]) { console.error(`node drive.mjs <${Object.keys(CMDS).join("|")}> <file with the options>`); process.exit(2); }
try {
  await CMDS[cmd](); if (cmd !== "render") save("seen.raw.json", tally.told());
} catch (e) {
  const to = tally.told().servers?.[NEVER]?.such[0] ?? (e instanceof Nothing ? led : ""); if (to) leave(6, `the page leads to ${to}, which is never looked at`);
  leave(e instanceof Nothing ? 6 : 1, e.message ?? e);
}
process.exit(0);   // the browser ends with this program
