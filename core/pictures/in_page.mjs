// What runs inside the page. Each function goes there as text, so it uses nothing from outside itself but `window.__ways`,
// which holds the project's own words (`.kit/looks.json`): scene, camera, ready, extra and the points, and `window.__see`.

/** `window.__see`, there before the page's own code runs: what of the page is shown, and why the rest is not. The two reasons:
 *  "out of view" is a scroll away, "hidden" is shut or covered and shows only once something is done. */
export const SEE = () => {
  const plain = (e) => e.tagName.toLowerCase() + (typeof e.className === "string" && e.className.trim() ? "." + e.className.trim().split(/\s+/)[0] : "");
  const see = window.__see = {
    /** It is laid out at all: what a shut `<details>` holds has a box and is not. */
    there(e) { return e.checkVisibility() && getComputedStyle(e).visibility === "visible"; },
    /** A name to find it by; one without a class or an id is named by the nearest thing around it that has one. */
    name(e) {
      const own = (e) => e.tagName.toLowerCase() + (e.id ? "#" + e.id : "") + [...e.classList].slice(0, 2).map((c) => "." + c).join("") + e.getAttributeNames().filter((a) => a.startsWith("data-") && !a.startsWith("data-look")).slice(0, 1).map((a) => `[${a}]`).join("");
      let p = e.id || e.classList.length ? null : e.parentElement; while (p && !p.id && !p.classList.length) p = p.parentElement;
      return (p && p !== document.body && p !== document.documentElement ? own(p) + " " : "") + own(e);
    },
    /** The words that a field shows; of a password only how many signs. */
    value(e) { return e.tagName === "SELECT" ? e.selectedOptions[0]?.text ?? "" : e.type === "password" ? "\u2022".repeat(e.value.length) : e.value; },
    /** A thing with a ground of its own hides what is under it; a clear one, however large, does not. */
    solid(e) { if (/^(IMG|VIDEO|CANVAS)$/.test(e.tagName)) return true; const c = getComputedStyle(e), m = /^rgba?\(([^)]+)\)/.exec(c.backgroundColor), p = m ? m[1].split(/[,\s/]+/).map(Number) : null; return c.backgroundImage !== "none" || (p ? (p[3] ?? 1) >= 0.9 : !/^(transparent|color\(.*\/ 0(\.\d+)?\))$/.test(c.backgroundColor)); },
    covered(e, x, y) { for (const o of document.elementsFromPoint(x, y)) { if (o === e || o.contains(e)) return false; if (see.solid(o)) return true; } return false; },
    /** From here on a part that lets the mouse through is seen too, until the answer is called. */
    through() { const all = new CSSStyleSheet(); all.replaceSync("*, *::before, *::after { pointer-events: auto !important }"); document.adoptedStyleSheets = [...document.adoptedStyleSheets, all]; return () => { document.adoptedStyleSheets = document.adoptedStyleSheets.filter((x) => x !== all); }; },
    /** What is left of a box after the window and every box around it that cuts: `{box, why}`. `own`: `e` itself cuts too. */
    shown(e, b, own, css = getComputedStyle) {
      let [x, y, r, d] = [b[0], b[1], b[0] + b[2], b[1] + b[3]], was = own ? "" : css(e).position; const root = document.scrollingElement, no = (why) => ({ box: null, why });
      if (b[2] <= 0 || b[3] <= 0) return no("hidden");
      for (let n = own ? e : e.parentElement; n && n !== document.body && was !== "fixed"; n = n.parentElement) {
        const c = css(n); if (was === "absolute" && c.position === "static") continue;
        if (c.overflowX !== "visible" || c.overflowY !== "visible") {
          const q = n.getBoundingClientRect(); x = Math.max(x, q.x); y = Math.max(y, q.y); r = Math.min(r, q.right); d = Math.min(d, q.bottom);
          if (r - x <= 1 || d - y <= 2) return no(/auto|scroll/.test(c.overflowX + c.overflowY) ? see.shown(n, [q.x, q.y, q.width, q.height], false, css).why || "out of view" : "hidden");
        }
        was = c.position;
      }
      const far = was === "fixed" || r + scrollX <= 0 || d + scrollY <= 0 || x + scrollX >= root.scrollWidth || y + scrollY >= root.scrollHeight;   // no scroll leads there
      x = Math.max(0, x); y = Math.max(0, y); r = Math.min(innerWidth, r); d = Math.min(innerHeight, d);
      return r - x > 1 && d - y > 2 ? { box: [x, y, r - x, d - y], why: "" } : no(far ? "hidden" : "out of view");
    },
    /** Each text of the page, with a name by which it is known again after the page was opened anew; with `fields` also what
     *  stands in a field. */
    texts(fields) {
      const out = [], count = new Map(), alphas = new Map(), alpha = (e) => { if (!e || e.nodeType !== 1) return 1; let a = alphas.get(e); if (a === undefined) alphas.set(e, a = +getComputedStyle(e).opacity * alpha(e.parentElement)); return a; };
      const add = (e, words, range) => {   // `range`: what knows its boxes, the text's own or the field
        const text = words.trim().replace(/\s+/g, " "); if (!text) return;
        const k = `'${text.slice(0, 28)}' ${plain(e)}`, n = (count.get(k) ?? 0) + 1; count.set(k, n); const q = range.getBoundingClientRect();
        out.push({ e, text, range, box: [q.x, q.y, q.width, q.height], alpha: alpha(e), name: n > 1 ? `${k} #${n}` : k, why: !see.there(e) || alpha(e) < 0.05 || !q.width ? "hidden" : "" });
      };
      const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
      for (let t = walk.nextNode(); t; t = walk.nextNode()) {
        const e = t.parentElement; if (!t.textContent.trim() || !e || e.closest("script,style,noscript,template,canvas,textarea,title,desc,option")) continue;
        const range = document.createRange(); range.selectNodeContents(t); add(e, t.textContent, range);
      }
      if (fields) for (const e of document.querySelectorAll("select,textarea,input:not([type=checkbox],[type=radio],[type=range],[type=color],[type=file],[type=image],[type=hidden])")) add(e, see.value(e), e);
      return out;
    },
    /** `[name, why it was not looked at]` of the words that a style writes: they are no text of the page, and no lens reads them. */
    written() {
      const out = [];
      for (const e of document.querySelectorAll("body, body *")) for (const part of ["::before", "::after"]) {
        const c = getComputedStyle(e, part); if (c.content === "none" || c.content === "normal" || c.display === "none" || !/"[^"]*[\p{L}\p{N}]|attr\(|counters?\(/u.test(c.content.replace(/url\([^)]*\)/g, ""))) continue;
        const q = e.getBoundingClientRect(); out.push([`${c.content.slice(0, 30)} ${plain(e)}${part}`, !see.there(e) || c.visibility !== "visible" ? "hidden" : (q.width && q.height && see.shown(e, [q.x, q.y, q.width, q.height], false).why) || "written by a style"]);
      }
      return out;
    },
    /** `[name, why it is not shown]` of each text, for a lens that watches boxes. */
    count() { return see.texts().map((t) => [t.name, t.why || see.shown(t.e, t.box, true).why]); },
  };
};

/** Every animation frame of a drawn scene (a canvas): each block, label and crumb with its box, alpha and draw order. */
export const SCENE_SAMPLER = () => {
  const r1 = (v) => Math.round(v * 10) / 10, r3 = (v) => Math.round(v * 1000) / 1000;
  let frames = [], on = false;
  const tick = () => {
    if (!on) return;
    const s = window.__ways.scene(); const W = s.viewport.w, H = s.viewport.h; const d = [];
    const kids = new Map(s.nodes.map((n) => [n.id, n.childrenAlpha]));
    const seen = (b) => b && b.w > 0 && b.x < W && b.y < H && b.x + b.w > 0 && b.y + b.h > 0;
    s.nodes.forEach((n, z) => {
      if (!seen(n.bounds)) return;
      const a = (n.parent ? kids.get(n.parent) ?? 1 : 1) * (n.dimAlpha ?? 1), b = n.bounds;
      d.push([n.id + "|block", "", r1(b.x), r1(b.y), r1(b.w), r1(b.h), r3(a), r1(b.x), r1(b.y), z]);
      const l = n.label;
      if (l && seen(l.bounds)) d.push([n.id + "|label", l.text, r1(l.bounds.x), r1(l.bounds.y), r1(l.bounds.w), r1(l.bounds.h), r3((l.alpha ?? 1) * a), r1(l.bounds.x), r1(l.bounds.y), 100000 + z]);
      (l?.crumbs ?? []).forEach((c, i) => { if (seen(c.bounds)) d.push([`${n.id}|crumb|${i}`, c.text, r1(c.bounds.x), r1(c.bounds.y), r1(c.bounds.w), r1(c.bounds.h), r3(c.alpha * a), r1(c.bounds.x), r1(c.bounds.y), 200000 + z]); });
    });
    const c = window.__ways.camera();
    frames.push({ ms: r1(performance.now()), cam: [c.cx, c.cy, c.zoom], d, ...(window.__ways.extra ? { extra: window.__ways.extra() } : {}) });
    requestAnimationFrame(tick);
  };
  window.__look = {
    start() { frames = []; on = true; requestAnimationFrame(tick); },
    mark(m, turns) { frames.push({ ms: r1(performance.now()), mark: m, turns }); },
    stop() { on = false; const f = frames; frames = []; return f; },
  };
};

/** Every animation frame of an ordinary page: which boxes changed, came or went. A row is
 *  [key, name, sign, x, y, w, h, alpha, parent's key, moving]; `sign` finds a box again after the page has built it anew;
 *  x and y do not count scrolling; `moving` is 1 in an animation that ends, 2 in one that does not, 0.5 in one that does not
 *  and changes only how the thing looks. One that ends and changes only that is none: a box that also leaps has leapt. */
export const BOX_SAMPLER = (most) => {
  const r1 = (v) => Math.round(v * 10) / 10, keys = new WeakMap(), signs = new WeakMap(), names = new WeakMap(), things = new Map();
  const looks = new WeakMap(), only = (a) => { if (!looks.has(a)) looks.set(a, a.effect.getKeyframes().flatMap(Object.keys).every((k) => /^(offset|computedOffset|easing|composite|visibility|opacity|fill|stroke|filter|backdropFilter)$|color|shadow|^background/i.test(k))); return looks.get(a); };
  let next = 1, last = new Map(), frames = [], on = false, full = false;
  const key = (e) => { if (!keys.has(e)) keys.set(e, next++); return keys.get(e); };
  const plain = (e) => e.tagName.toLowerCase() + (e.id ? "#" + e.id : "") + (typeof e.className === "string" && e.className.trim() ? "." + e.className.trim().split(/\s+/).slice(0, 2).join(".") : "");
  const name = (e) => { if (!names.has(e)) names.set(e, plain(e)); return names.get(e); };
  const sign = (e) => {
    if (!signs.has(e)) {
      const text = (e.textContent ?? "").trim().replace(/\s+/g, " ").slice(0, 40), tag = e.tagName.toLowerCase() + "." + (typeof e.className === "string" ? e.className.trim().split(/\s+/)[0] : "");
      const up = e.parentElement;
      signs.set(e, text ? `${tag} ${text}` : up ? `${sign(up)} > ${tag} ${[...up.children].indexOf(e)}` : tag);
    }
    return signs.get(e);
  };
  const look = () => {
    const now = new Map(), W = innerWidth, H = innerHeight, how = new Map();
    for (const a of document.getAnimations()) {
      const t = a.effect?.target;
      if (t && a.playState === "running" && !a.effect.pseudoElement) how.set(t, Math.max(how.get(t) ?? 0, a.effect.getComputedTiming().endTime === Infinity ? (only(a) ? 0.5 : 2) : only(a) ? 0 : 1));
    }
    const go = (e, parent, alpha, sx, sy, moving) => {
      if (now.size >= most) { full = true; return; }
      const cs = getComputedStyle(e); if (cs.display === "none") return;
      const b = e.getBoundingClientRect(), a = alpha * +cs.opacity, m = Math.max(moving, how.get(e) ?? 0);
      if (cs.position === "fixed") { sx = 0; sy = 0; }
      const inside = b.width > 0 && b.height > 0 && b.x < W && b.y < H && b.x + b.width > 0 && b.y + b.height > 0;
      if (!inside && cs.display !== "contents" && (cs.overflowX !== "visible" || b.width === 0 && !e.children.length)) return;
      let own = parent;
      if (inside && cs.visibility === "visible") { own = key(e); things.set(own, e); now.set(own, [own, name(e), sign(e), r1(b.x + sx), r1(b.y + sy), r1(b.width), r1(b.height), Math.round(a * 100) / 100, parent, m]); }
      if (e.tagName === "svg" || e.tagName === "CANVAS" || e.tagName === "IFRAME") return;
      const root = e === document.body || e === document.documentElement;
      for (const c of e.children) go(c, own, a, root ? sx : sx + e.scrollLeft, root ? sy : sy + e.scrollTop, m);
    };
    if (document.body) go(document.body, 0, 1, scrollX, scrollY, 0);
    return now;
  };
  const tick = () => {
    if (!on) return;
    const now = look(), set = [], gone = [];
    for (const [k, row] of now) { const was = last.get(k); if (was && !row.some((v, i) => v !== was[i])) continue; if (was) { signs.delete(things.get(k)); row[2] = sign(things.get(k)); } set.push(row); }
    for (const k of last.keys()) if (!now.has(k)) { gone.push(k); things.delete(k); }
    last = now; frames.push({ ms: r1(performance.now()), set, gone });
    requestAnimationFrame(tick);
  };
  window.__look = {
    start() { frames = []; last = new Map(); on = true; requestAnimationFrame(tick); },
    mark(m, at) { frames.push({ ms: r1(performance.now()), mark: m, at }); },
    keyAt(x, y) { const e = document.elementFromPoint(x, y); return e ? key(e) : 0; },
    stop() { on = false; const f = frames; frames = []; return { frames: f, full }; },
  };
};

/** The texts on a drawn scene and in the page, each where it is really seen, and the pairs of which one hides the other.
 *  `lines`: each line of text that is there, with the reason why it was not looked at. */
export const TEXTS = () => {
  const W = innerWidth, H = innerHeight, canvas = [], dom = [], own = [], lines = [], see = window.__see, back = see.through(); const s = window.__ways?.scene?.() ?? null;
  const top = (x, y) => document.elementFromPoint(Math.min(W - 1, Math.max(0, x)), Math.min(H - 1, Math.max(0, y)));
  if (s) {
    const kids = new Map(s.nodes.map((n) => [n.id, n.childrenAlpha]));
    for (const n of s.nodes) {
      const a = (n.parent ? kids.get(n.parent) ?? 1 : 1) * (n.dimAlpha ?? 1); const blk = [n.bounds.x, n.bounds.y, n.bounds.w, n.bounds.h];
      const add = (key, text, b, al) => { if (!b || b.w <= 0 || b.x > W || b.y > H || b.x + b.w < 0 || b.y + b.h < 0) return; const t = top(b.x + b.w / 2, b.y + b.h / 2); if (t && t.tagName !== "CANVAS") return; canvas.push({ key, text, box: [b.x, b.y, b.w, b.h], a: al, block: blk }); };
      if (n.label) add(n.id + "|label", n.label.text, n.label.bounds, (n.label.alpha ?? 1) * a);
      (n.label?.crumbs ?? []).forEach((c, i) => add(`${n.id}|crumb|${i}`, c.text, c.bounds, c.alpha * a));
    }
  }
  const rolls = document.scrollingElement.scrollHeight > H + 1;
  for (const { e, text, range, name: id, why } of see.texts()) {
    if (why) { lines.push([id, why]); continue; }
    const cs = getComputedStyle(e); let clip = null;
    for (let n = e; n && n !== document.body; n = n.parentElement) {
      const c = getComputedStyle(n); if (c.overflowX === "visible" && c.overflowY === "visible") continue;
      if (/auto|scroll/.test(c.overflowX + c.overflowY)) break;
      const b = n.getBoundingClientRect(); clip = [b.x, b.y, b.width, b.height]; break;
    }
    const rects = [...range.getClientRects()], twice = rects.length > 1 && rects[0].x === rects[1].x && rects[0].y === rects[1].y;
    const ell = cs.textOverflow === "ellipsis" && (twice || e.scrollWidth > e.clientWidth + 1);
    for (const [i, q] of rects.entries()) {
      if (q.width < 1 || q.height < 1) continue;
      const { box, why } = see.shown(e, [q.x, q.y, q.width, q.height], true), mx = q.x + q.width / 2, my = q.y + q.height / 2;
      const half = box && !clip && (mx < box[0] || my < box[1] || mx > box[0] + box[2] || my > box[1] + box[3]) && (rolls || (mx >= 0 && my >= 0 && mx < W && my < H));   // the edge of what scrolls goes through it
      const not = why || (half ? "out of view" : see.covered(e, box[0] + box[2] / 2, box[1] + box[3] / 2) ? "hidden" : dom.length >= 1500 ? "past the first 1500" : "");
      lines.push([i ? `${id} line ${i + 1}` : id, not]);
      if (!not) {
        const wide = ell && clip ? Math.min(q.right, clip[0] + clip[2]) - q.x : q.width;   // of a shortened text only what is left of it
        dom.push({ sel: see.name(e), text: text.slice(0, 40), box: [q.x, q.y, wide, q.height], seen: box, clip, ell }); own.push(e);
      }
      if (ell) break;   // the browser names it twice, whole and shortened
    }
  }
  // Two texts whose boxes cross are no clash where something solid lies between them, as a menu over a list does.
  const hidden = [];
  for (let i = 0; i < dom.length; i++) for (let j = i + 1; j < dom.length; j++) {
    const a = dom[i].seen, b = dom[j].seen; const x0 = Math.max(a[0], b[0]), x1 = Math.min(a[0] + a[2], b[0] + b[2]), y0 = Math.max(a[1], b[1]), y1 = Math.min(a[1] + a[3], b[1] + b[3]);
    if (x1 - x0 <= 1 || y1 - y0 <= 1 || own[i].contains(own[j]) || own[j].contains(own[i])) continue;
    let up = null;   // the one that lies on top
    for (const e of document.elementsFromPoint((x0 + x1) / 2, (y0 + y1) / 2)) {
      const one = e.contains(own[i]), two = e.contains(own[j]);
      if (one && two) break;
      up ??= own[i].contains(e) ? own[i] : own[j].contains(e) ? own[j] : null;
      if (see.solid(e)) { if (!up || e.contains(up) || !(one || two)) hidden.push([i, j]); break; }
    }
  }
  back();
  return { canvas, dom, hidden, lines: [...lines, ...see.written()], rolls, panels: (s?.boxes ?? []).map((b) => [b.x, b.y, b.w, b.h]) };
};

/** Every animation that runs within `ms`, once for each thing and property. `ms` 0: until `window.__watched()` is called. */
export const WATCH = (ms) => new Promise((done) => {
  const seen = new Map(); const t0 = performance.now(); let end = false;
  window.__watched = () => { end = true; };
  const name = (e) => !e ? "?" : e.tagName.toLowerCase() + (typeof e.className === "string" && e.className.trim() ? "." + e.className.trim().split(/\s+/)[0] : "") + (e.getAttributeNames().filter((a) => a.startsWith("data-")).slice(0, 1).map((a) => `[${a}]`).join(""));
  const tick = (now) => {
    for (const a of document.getAnimations()) {
      const t = a.effect?.getTiming(); const kf = a.effect?.getKeyframes?.() ?? [];
      const prop = a.transitionProperty ?? a.animationName ?? (Object.keys(kf[0] ?? {}).filter((k) => !["offset", "computedOffset", "easing", "composite"].includes(k)).join("+") || "?");
      const k = name(a.effect?.target) + (a.effect?.pseudoElement ?? "") + " " + prop;
      if (seen.has(k) || !t) continue;
      const named = Boolean(a.animationName) || !a.transitionProperty;   // its curve stands in the keyframes
      const ease = t.easing !== "linear" || !named ? t.easing : (kf[0]?.easing ?? "linear");
      const r = a.effect.target?.getBoundingClientRect?.();
      seen.set(k, { target: name(a.effect?.target) + (a.effect?.pseudoElement ?? ""), prop, ms: +t.duration || 0, delay: t.delay, ease, loop: t.iterations === Infinity, still: kf.length > 2, at: Math.round(now - t0), box: r ? [r.x, r.y, r.width, r.height] : null });
    }
    if (ms ? now - t0 < ms : !end) requestAnimationFrame(tick); else done([...seen.values()]);
  };
  requestAnimationFrame(tick);
});

/** The page's own times and curves: custom properties on `:root`. */
export const OWN_TOKENS = () => {
  const out = {}; const root = getComputedStyle(document.documentElement);
  const rules = (list) => { for (const r of list) { if (r.style && /:root|^html\b/.test(r.selectorText ?? "")) for (const p of r.style) if (p.startsWith("--")) out[p] = root.getPropertyValue(p).trim(); if (r.cssRules) rules(r.cssRules); } };
  for (const s of document.styleSheets) try { rules(s.cssRules); } catch { /* a sheet of another origin cannot be read */ }
  return out;
};

/** The texts with their computed colours, for the contrast lens; `texts` as `lines` above. */
export const INKS = (most) => {
  const out = [], texts = [], seen = new Set(), see = window.__see, back = see.through();
  const dot = new OffscreenCanvas(1, 1).getContext("2d", { willReadFrequently: true });
  const rgba = (text) => {
    const m = /^rgba?\(([^)]+)\)/.exec(text); if (m) return m[1].split(/[,\s/]+/).filter(Boolean).map(Number);
    dot.clearRect(0, 0, 1, 1); dot.fillStyle = "#000"; dot.fillStyle = text; dot.fillRect(0, 0, 1, 1);
    const p = dot.getImageData(0, 0, 1, 1).data; return p[3] ? [p[0], p[1], p[2], p[3] / 255] : null;
  };
  /** None where the letters are filled with a picture or with nothing: then the ink is measured in the picture. */
  const ink = (text) => { const p = /^(none|url)/.test(text) ? null : rgba(text); return p?.[3] === 0 ? null : p; };
  for (const { e, text, range, alpha: op, name, why: gone } of see.texts(true)) {
    if (seen.has(e)) { texts.push([name, ""]); continue; }   // more words of the same thing, in the same colour
    let box = null, not = gone;   // its first line that is seen: the middle of all of them may be a word with a ground of its own
    if (!gone) for (const q of range.getClientRects()) {
      const one = see.shown(e, [q.x, q.y, q.width, q.height], true), b = one.box;
      if (b && !see.covered(e, b[0] + b[2] / 2, b[1] + b[3] / 2)) { box = b; break; }
      if (not !== "out of view") not = one.why || "hidden";
    }
    if (box) not = out.length >= most ? `past the first ${most}` : "";
    texts.push([name, not]); if (not) continue;
    seen.add(e); const cs = getComputedStyle(e), drawn = e.namespaceURI.endsWith("/svg"), p = ink(drawn ? cs.fill : cs.webkitTextFillColor);
    const off = Boolean(e.closest(":disabled,[aria-disabled=true],[inert]"));
    out.push({ key: see.name(e), text: text.slice(0, 30), box, px: parseFloat(cs.fontSize), bold: +cs.fontWeight >= 600, fg: p ? p.slice(0, 3) : null, a: (p?.[3] ?? 1) * op * (drawn ? +cs.fillOpacity : 1), off });
  }
  for (const n of window.__ways?.scene?.().nodes ?? []) { const l = n.label, b = l?.bounds; if (b && b.w > 2 && b.x >= 0 && b.y >= 0 && b.x + b.w <= innerWidth && b.y + b.h <= innerHeight && document.elementFromPoint(b.x + b.w / 2, b.y + b.h / 2)?.tagName === "CANVAS") out.push({ key: n.id + "|label", text: l.text, box: [b.x, b.y, b.w, b.h], px: l.px, bold: false, fg: null, canvas: true }); }
  back(); return { items: out, texts: [...texts, ...see.written()] };
};

/** In an empty page of our own: the ground and the ink under each text, measured in the picture itself. */
export const MEASURE = async ({ png, items }) => {
  const bytes = Uint8Array.from(atob(png), (c) => c.charCodeAt(0));
  const bmp = await createImageBitmap(new Blob([bytes], { type: "image/png" }), { colorSpaceConversion: "none", premultiplyAlpha: "none" });
  const g = new OffscreenCanvas(bmp.width, bmp.height).getContext("2d", { willReadFrequently: true }); g.drawImage(bmp, 0, 0);
  const img = g.getImageData(0, 0, bmp.width, bmp.height);
  const lin = (c) => { c /= 255; return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; };
  const lum = ([r, g, b]) => 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
  const ratio = (a, b) => { const x = lum(a), y = lum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };
  const hex = (c) => "#" + c.map((v) => Math.round(v).toString(16).padStart(2, "0")).join("");
  const crop = ([x, y, w, h]) => {
    const px = []; const x0 = Math.max(0, Math.floor(x)), y0 = Math.max(0, Math.floor(y)), x1 = Math.min(img.width, Math.ceil(x + w)), y1 = Math.min(img.height, Math.ceil(y + h));
    for (let j = y0; j < y1; j++) for (let i = x0; i < x1; i++) { const k = (j * img.width + i) * 4; px.push([img.data[k], img.data[k + 1], img.data[k + 2]]); }
    return px;
  };
  const dominant = (px) => { const m = new Map(); let best = null; for (const p of px) { const k = (p[0] >> 2) << 12 | (p[1] >> 2) << 6 | p[2] >> 2; const e = m.get(k) ?? { n: 0, c: p }; e.n++; m.set(k, e); if (!best || e.n > best.n) best = e; } return best?.c ?? null; };
  const ink = (px, bg) => { const r = px.map((p) => ratio(p, bg)).sort((a, b) => b - a); return r[Math.min(3, r.length - 1)]; };
  return items.map((t) => {
    const px = crop(t.box); const bg = dominant(px); if (!bg) return null;
    const a = Math.min(1, t.a ?? 1), fg = t.fg ? t.fg.map((v, i) => v * a + bg[i] * (1 - a)) : null;
    return { key: t.key, text: t.text, px: t.px, bold: t.bold, off: t.off, box: t.box, bg: hex(bg), fg: fg ? hex(fg) : "", computed: fg ? +ratio(fg, bg).toFixed(2) : null, ink: +ink(px, bg).toFixed(2) };
  }).filter(Boolean);
};

/** What a person could press now, from top to bottom, at most `each` of one kind; with `rows` also what `HOVERED` marked. The
 *  others are there too, each with the reason `why` it cannot be tried. With `mark` those that are seen are known from then on: `old`. */
export const CONTROLS = ([each, rows, mark]) => {
  const old = window.__see.old ??= new WeakSet(), out = [], kinds = new Map(); const hand = (e) => e && getComputedStyle(e).cursor === "pointer";
  const kind = (e) => e.tagName + "." + (typeof e.className === "string" ? e.className.trim().split(/\s+/).slice(0, 2).join(".") : "");
  for (const e of document.body.querySelectorAll("*")) {
    if (e.closest("svg") && e.tagName !== "svg") continue;
    if (!e.matches("button,a[href],summary,input,select,textarea,[role=button],[role=tab],[role=menuitem]") && !(hand(e) && !hand(e.parentElement)) && !(rows && e.hasAttribute("data-look-row"))) continue;
    if (!rows && e.matches(":disabled,[aria-disabled=true]")) continue;
    const b = e.getBoundingClientRect(), x = b.x + b.width / 2, y = b.y + b.height / 2;
    const name = e.tagName.toLowerCase() + (typeof e.className === "string" && e.className.trim() ? "." + e.className.trim().split(/\s+/)[0] : ""), text = (e.getAttribute("aria-label") || e.textContent || e.title || "").trim().replace(/\s+/g, " ").slice(0, 28);
    const say = (why) => { if (mark && why !== "hidden") old.add(e); out.push({ old: old.has(e), x, y, box: [b.x, b.y, b.width, b.height], name, text, at: `${name}${text ? ` '${text}'` : ""} at ${Math.round(x)},${Math.round(y)}`, why }); };
    if (b.width < 3 || b.height < 3 || getComputedStyle(e).visibility !== "visible") { say("hidden"); continue; }
    const { box: q, why } = window.__see.shown(e, [b.x, b.y, b.width, b.height], false); if (why) { say(why); continue; }
    if (x < q[0] || y < q[1] || x >= q[0] + q[2] || y >= q[1] + q[3]) { say("out of view"); continue; }
    const hit = document.elementFromPoint(x, y); if (!hit || !(hit === e || e.contains(hit))) { say("hidden"); continue; }
    const k = kind(e) + " in " + kind(e.parentElement ?? e), n = kinds.get(k) ?? 0; kinds.set(k, n + 1); say(n >= each ? "like others, past --each" : "");
  }
  return out.sort((a, b) => a.y - b.y || a.x - b.x);
};

/** The parts of the page that scroll, the page itself first: `{part, half, far}`, or `{part, side}` of one that goes sideways only.
 *  With `mark` each can be found again by its number. */
export const SCROLLS = (mark) => {
  const root = document.scrollingElement, count = new Map(), out = [];
  for (const e of [root, ...document.querySelectorAll("body *")]) {
    const far = e.scrollHeight - e.clientHeight, wide = e.scrollWidth - e.clientWidth; if (far <= 20 && wide <= 20) continue;
    const c = getComputedStyle(e), goes = (over) => e === root ? over !== "hidden" : /auto|scroll/.test(over);
    const down = far > 20 && e.clientHeight > 60 && goes(c.overflowY), side = wide > 20 && e.clientWidth > 60 && goes(c.overflowX); if (!(down || side) || !window.__see.there(e)) continue;
    const name = window.__see.name(e), n = (count.get(name) ?? 0) + 1, v = e === root ? innerHeight : e.clientHeight; count.set(name, n);
    if (mark) e.setAttribute("data-look-scroll", out.length);
    out.push({ part: n > 1 ? `${name} #${n}` : name, half: v / 2, far: down ? e.scrollHeight - v : 0, side });
  }
  return out;
};

/** Whether there is anything to look at, and what no lens looks into. */
export const BLIND = () => {
  const name = (e) => e.tagName.toLowerCase() + (e.id ? "#" + e.id : ""), shown = (e, w = 8, h = 8) => { const b = e.getBoundingClientRect(); return b.width >= w && b.height >= h && getComputedStyle(e).visibility === "visible"; };
  const all = [...document.querySelectorAll("body *")], scene = Boolean(window.__ways?.scene);
  const pick = (ok) => all.filter(ok).slice(0, 50).map(name);
  return {
    any: scene || Boolean(document.body?.innerText?.trim()) || all.some((e) => e.matches("img,svg,video,canvas,button,input,select,textarea") && shown(e, 4, 4)),
    frames: pick((e) => /^(IFRAME|FRAME|OBJECT|EMBED)$/.test(e.tagName) && shown(e)),
    shadows: pick((e) => (e.shadowRoot || (e.tagName.includes("-") && !e.childNodes.length)) && shown(e)),   // a closed one does not say that it is there
    drawn: scene ? [] : pick((e) => e.tagName === "CANVAS" && shown(e, 100, 60)),
  };
};

/** Whether anything of the page still changes: its boxes and its running animations as one text. */
export const STILL = () => {
  let sum = 0, n = 0;
  for (const e of document.querySelectorAll("body *")) { if (n++ > 3000) break; const b = e.getBoundingClientRect(); sum = (sum * 31 + b.x * 7 + b.y * 13 + b.width * 17 + b.height * 19) % 1e9; }
  const busy = document.getAnimations().some((a) => a.playState === "running" && a.effect?.getComputedTiming().endTime !== Infinity);
  return busy ? `busy ${performance.now()}` : `${n} ${sum}`;
};

/** What draws the page: a graphics card by its name, or a program that stands in for one. */
export const CARD = () => { const g = document.createElement("canvas").getContext("webgl"), i = g?.getExtension("WEBGL_debug_renderer_info"); return g ? String(g.getParameter(i ? i.UNMASKED_RENDERER_WEBGL : g.RENDERER)) : "none"; };
