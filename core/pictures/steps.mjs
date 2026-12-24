// The ways to a state, as short words: the project's own from `.kit/looks.json`, and `rest`, `load`, `hover`, `press`, `scroll`
// for any page. A step is one of WORDS below, the name of a state, or a list of them.
import { BLIND, CONTROLS, SEE, STILL } from "./in_page.mjs";
import { HOVERED } from "./parts.mjs";

export const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const WORDS = "key: type: down: up: click: hover: rclick: to: drag: away wheel: wait: settle size: run: move rest snap";
const HOVER_MS = 350, AWAY_MS = 200, PRESS_MS = 500, BACK_MS = 300;

/** There is nothing on the page that could be judged. */
export class Nothing extends Error {}

/** What was there to look at and was not. Each thing that is there is left until it was looked at, and every skip goes through
 *  `skip`, which names its reason; so "all of it was looked at" is counted and never claimed. */
export class Tally {
  kinds = {};
  of(kind) { return (this.kinds[kind] ??= { looked: new Set(), left: new Map() }); }
  looked(kind, name) { const k = this.of(kind); k.looked.add(name); k.left.delete(name); }
  /** "hidden" takes no other reason away: what was there once and not looked at stays named, also when it is shut later. */
  skip(kind, name, why) { const k = this.of(kind); if (!k.looked.has(name) && !(why === "hidden" && k.left.has(name))) k.left.set(name, why); }
  all(kind, list) { for (const [name, why] of list) if (why) this.skip(kind, name, why); else this.looked(kind, name); }
  /** `{kind: {why: {n, such: [its first names]}}}` of all that is left. */
  told() {
    const out = {};
    for (const [kind, { left }] of Object.entries(this.kinds)) for (const [name, why] of left) { const w = ((out[kind] ??= {})[why] ??= { n: 0, such: [] }); if (w.n++ < 3) w.such.push(name); }
    return out;
  }
}

export class Ways {
  /** `opts.tally` counts what was looked at, `opts.until` is when no new control is begun. */
  constructor(page, opts) {
    this.tally = opts.tally ??= new Tally(); this.page = page; this.O = opts; this.says = opts.says ?? {}; this.points = this.says.points ?? {}; this.scene = Boolean(this.says.canvas); }

  /** The project's words, there before the page's own code runs. */
  async words() {
    const c = this.says.canvas ?? {}; const fn = (js) => `() => (${js})`;
    const parts = ["scene", "camera", "ready", "extra"].filter((k) => c[k]).map((k) => `${k}: ${fn(c[k])}`);
    const points = Object.entries(this.points).map(([k, js]) => `${JSON.stringify(k)}: ${fn(js)}`);
    await this.page.addInitScript(SEE);
    await this.page.addInitScript({ content: `window.__ways = { ${[...parts, `points: { ${points.join(", ")} }`].join(", ")} };` });
  }

  address(at = "") {
    const u = this.O.url, whole = /^file:|^[a-z]+:\/\/[^/]+\/./i.test(u);
    return whole ? u + at : u.replace(/\/$/, "") + (at.startsWith("/") ? at : (this.says.start ?? "/") + at);
  }

  /** The page as nobody has touched it: no scenario inherits the settings of the one before. */
  async fresh(at = this.O.at ?? "") {
    const { page } = this;
    this.sound(await page.goto(this.address(at)));
    await page.evaluate(() => { try { localStorage.clear(); sessionStorage.clear(); } catch { /* a page without storage */ } });
    await page.goto("about:blank"); await page.goto(this.address(at));
    if (this.says.wait) await page.waitForFunction(this.says.wait, null, { timeout: 60000 });
    await page.evaluate(() => document.fonts?.ready.then(() => 1));
    await this.settle(); await this.something();
  }

  sound(answer) { if (answer && answer.status() >= 400) throw new Nothing(`the page answered ${answer.status()}: ${answer.url()}`); }

  /** An app may fetch its first words; a page that stays empty for 5 s has nothing to judge. */
  async something() {
    for (let left = 20, late = false; ; left--, late = true) {
      if (await this.blind()) return late ? this.settle() : undefined;
      if (!left) throw new Nothing(`nothing to look at: the page shows no text, no control and no picture${this.tally.told().parts?.["in a frame"] ? ", only a frame, and none is looked into" : ""}`);
      await wait(250);
    }
  }

  /** Notes what no lens looks into; answers whether there is anything else. */
  async blind() {
    const got = await this.page.evaluate(BLIND).catch(() => ({ any: true }));
    for (const [k, why] of [["frames", "in a frame"], ["shadows", "in a shadow root"], ["drawn", "drawn on a canvas"]]) for (const name of got[k] ?? []) this.tally.skip("parts", name, why);
    return got.any;
  }

  /** Until the camera, or without one the page's boxes, have not moved for 300 ms, at most `max`; then the app's own word. */
  async settle(max = 3000) {
    const t0 = Date.now(); let last = null, still = 0;
    while (Date.now() - t0 < max && still < 300) {
      const c = this.scene ? JSON.stringify(await this.page.evaluate(() => window.__ways.camera())) : await this.page.evaluate(STILL);
      still = c === last ? still + 100 : 0; last = c; await wait(100);
    }
    if (this.says.canvas?.ready) await this.page.evaluate(() => window.__ways.ready()).catch(() => {});
  }

  point(name) { return this.page.evaluate((n) => window.__ways.points[n](), name); }
  async middle() {
    if (this.points.free) { const p = await this.point("free"); return [p.x, p.y]; }
    const v = this.page.viewportSize(); return this.scene ? [v.width / 2, v.height / 2] : [2, 2];
  }

  async place(what) {
    if (this.points[what]) { const p = await this.point(what); return [p.x, p.y]; }
    const b = await this.page.locator(what).first().boundingBox(); if (!b) throw new Error(`nothing to see at '${what}'`);
    return [b.x + b.width / 2, b.y + b.height / 2];
  }

  async press(what, opts) {
    if (this.points[what]) { const [x, y] = await this.place(what); return this.page.mouse.click(x, y, opts); }
    return this.page.click(what, { force: true, ...opts });   // a closing thing may cover its own button
  }

  /** One step. `on` takes the marks and pictures: {mark(kind, turns), snap(phase)}. */
  async act(step, on = {}, deep = 0) {
    if (Array.isArray(step)) { for (const s of step) await this.act(s, on, deep); return; }
    const states = this.says.states ?? {};
    if (states[step] && deep < 5) return this.act(states[step], on, deep + 1);
    const { page } = this, cut = step.indexOf(":"), word = cut < 0 ? step : step.slice(0, cut), v = cut < 0 ? "" : step.slice(cut + 1);
    const nums = () => (v.match(/-?\d+(\.\d+)?/g) ?? []).map(Number);
    switch (word) {
      case "key": return page.keyboard.press(v);
      case "type": return page.keyboard.type(v, { delay: 40 });
      case "down": return page.keyboard.down(v);
      case "up": return page.keyboard.up(v);
      case "click": return this.press(v);
      case "rclick": return this.press(v, { button: "right" });
      case "hover": { if (!this.points[v]) return page.hover(v); const [x, y] = await this.place(v); return page.mouse.move(x, y); }
      case "to": { const [x, y] = await this.place(v); return page.mouse.move(x, y); }
      case "away": return page.mouse.move(3, page.viewportSize().height - 3);
      case "wait": return wait(+v);
      case "settle": return this.settle(v ? +v : undefined);
      case "size": { const [width, height] = nums(); return page.setViewportSize({ width, height }); }
      case "wheel": { const m = /^(-?\d+),(-?\d+)(?: x(\d+))?(?: @(\d+))?$/.exec(v); if (!m) throw new Error(`'${step}': write wheel:<x>,<y> x<times> @<ms>`); for (let i = 0; i < +(m[3] ?? 1); i++) { await page.mouse.wheel(+m[1], +m[2]); await wait(+(m[4] ?? 16)); } return; }
      case "drag": { const m = /^(.*) (-?\d+),(-?\d+)$/.exec(v); if (!m) throw new Error(`'${step}': write drag:<what> <x>,<y>`); const [x, y] = await this.place(m[1]); await page.mouse.move(x, y); await page.mouse.down(); await page.mouse.move(x + +m[2], y + +m[3], { steps: 20 }); return page.mouse.up(); }
      case "run": { let js = v; for (const k of Object.keys(this.points)) if (js.includes(`{${k}}`)) js = js.replaceAll(`{${k}}`, JSON.stringify(await this.point(k))); return page.evaluate(js); }
      case "move": return on.mark?.("move", v ? +v : 0);
      case "rest": return on.mark?.("rest", 0);
      case "snap": return on.snap?.(v || "rest");
      default: throw new Error(`no step '${step}' (states: ${Object.keys(states).join(", ") || "none"}; words: ${WORDS})`);
    }
  }

  /** Every control of the page in turn, `how` "hover" or "press"; the mouse also goes over each row that reacts to it. `before` and
   *  `after` stand around each one. */
  async crawl(how, before, after, { rows = how === "hover", each = this.O.each ?? 2, most = this.O.most ?? 80 } = {}) {
    const { page } = this; const [mx, my] = await this.middle(); await page.mouse.move(mx, my); await wait(BACK_MS);
    if (rows) for (const rule of await page.evaluate(HOVERED)) this.tally.skip("rows that react", rule, "by a rule that cannot be read");
    const kind = `controls, ${how}`, there = await page.evaluate(CONTROLS, [each, rows, true]), all = there.filter((c) => !c.why); let tried = 0;
    for (const c of there) this.tally.skip(kind, c.at, c.why || "after the time was up, --limit gives more");
    for (const c of all.splice(most)) this.tally.skip(kind, c.at, "past --most");
    const called = (c) => c.name + (c.text ? ` '${c.text}'` : ""), shown = (list) => { const n = new Map(); for (const c of list) if (c.why !== "hidden") n.set(called(c), (n.get(called(c)) ?? 0) + 1); return n; }, known = shown(there), met = new Map();
    let clean = await page.evaluate(STILL);
    for (const c of all) {
      if (Date.now() > (this.O.until ?? Infinity)) break;
      tried++;
      const label = `${how} ${called(c)}`;
      if (how === "press") { await page.mouse.move(c.x, c.y); await wait(HOVER_MS); }
      await before(label, c);
      if (how === "press") { await page.mouse.down(); await wait(60); await page.mouse.up(); await wait(PRESS_MS); } else { await page.mouse.move(c.x, c.y); await wait(HOVER_MS); }
      await after(label, c); this.tally.looked(kind, c.at);
      if (how === "press") await this.blind();
      const now = await page.evaluate(CONTROLS, [Infinity, false]).catch(() => []), count = shown(now);
      if (how === "press") for (const [k, n] of count) for (let i = known.get(k) ?? 0; i < n; i++) this.tally.skip(kind, i ? `${k} #${i + 1}` : k, "there only after a press");
      else for (const d of now) {   // what is there only while the mouse is on `c`: on to it from there, `each` of one name
        const k = called(d), had = met.get(k) ?? new Set(); if (d.old || d.why === "hidden" || count.get(k) <= (known.get(k) ?? 0) || had.has(d.at)) continue;
        met.set(k, had.add(d.at)); const why = d.why || (had.size > each ? "like others, past --each" : tried >= most ? "past --most" : Date.now() > (this.O.until ?? Infinity) ? "after the time was up, --limit gives more" : "");
        if (why) { this.tally.skip(kind, d.at, why); continue; }
        tried++; await before(`hover ${k}`, d); await page.mouse.move(d.x, d.y); await wait(HOVER_MS); await after(`hover ${k}`, d); this.tally.looked(kind, d.at);
      }
      if (how === "press") await page.keyboard.press("Escape").catch(() => {});
      await page.mouse.move(mx, my); await wait(how === "press" ? BACK_MS : AWAY_MS);
      if (how === "press" && await page.evaluate(STILL).catch(() => "") !== clean) { await this.fresh(); await page.mouse.move(mx, my); await wait(BACK_MS); clean = await page.evaluate(STILL); }
    }
    return { controls: tried };
  }
}
