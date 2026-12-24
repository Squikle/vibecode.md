// How the parts of a page sit beside each other: texts, signs (svg, img), key caps, buttons and fields. It runs inside the page,
// so it uses nothing from outside itself but `window.__see`.

/** Four kinds of fault, each with the boxes of its parts:
 *  over   two parts lie on each other in one row, and nothing says that one is meant to hide the other
 *  close  two neighbours in one line with almost no room between them
 *  last   a scrolling box in which almost all fits, with its last line faded or cut by the edge
 *  alone  a button alone in a line under other buttons */
export const PARTS = () => {
  const out = { over: [], close: [], last: [], alone: [] }, LINE = 20, NEAR = 4, NEARLY = 32;
  const back = window.__see.through();   // else a part that lets the mouse through is not seen
  const styles = new Map(), css = (e) => { let c = styles.get(e); if (!c) styles.set(e, c = getComputedStyle(e)); return c; };
  const alphas = new Map(), alpha = (e) => { if (!e || e.nodeType !== 1) return 1; let a = alphas.get(e); if (a === undefined) alphas.set(e, a = +css(e).opacity * alpha(e.parentElement)); return a; };
  const clear = (color) => /^transparent$|^rgba\(.*, 0(\.0\d*)?\)$|\/ 0(\.0\d*)?\)$/.test(color);
  const ground = (e) => /^(IMG|VIDEO|CANVAS)$/.test(e.tagName) || css(e).backgroundImage !== "none" || !clear(css(e).backgroundColor);
  const solid = (e) => { const c = css(e), m = /^rgba\([^)]*, ([\d.]+)\)$|\/ ([\d.]+)\)$/.exec(c.backgroundColor); return /^(IMG|VIDEO|CANVAS)$/.test(e.tagName) || c.backgroundImage !== "none" || (!clear(c.backgroundColor) && (!m || +(m[1] ?? m[2]) >= 0.9)); };
  const framed = (e) => ground(e) || css(e).boxShadow !== "none" || (parseFloat(css(e).borderTopWidth) > 0 && !clear(css(e).borderTopColor)) || (css(e).outlineStyle !== "none" && parseFloat(css(e).outlineWidth) > 0);
  const { name, value, there } = window.__see;
  const words = (e) => (e.getAttribute("aria-label") || e.textContent || e.placeholder || "").trim().replace(/\s+/g, " ").slice(0, 28);
  const visible = (e, b, own) => window.__see.shown(e, b, own, css).box;
  const cross = (a, b) => { const x = Math.max(a[0], b[0]), y = Math.max(a[1], b[1]), w = Math.min(a[0] + a[2], b[0] + b[2]) - x, h = Math.min(a[1] + a[3], b[1] + b[3]) - y; return w > 0 && h > 0 ? [x, y, w, h] : null; };
  const within = (a, b) => a[0] >= b[0] - 1 && a[1] >= b[1] - 1 && a[0] + a[2] <= b[0] + b[2] + 1 && a[1] + a[3] <= b[1] + b[3] + 1;
  const both = (a, b) => { let n = a; while (n && !n.contains(b)) n = n.parentElement; return n; };
  const stacks = new Map(), at = (x, y) => { const k = `${Math.round(x)} ${Math.round(y)}`; let l = stacks.get(k); if (!l) stacks.set(k, l = document.elementsFromPoint(x, y)); return l; };
  /** Nothing solid of another part lies on it there; `but` may. */
  const bare = (e, x, y, but) => { for (const o of at(x, y)) { if (o === e || o.contains(e) || e.contains(o)) return true; if (but && (o === but || but.contains(o))) continue; if (solid(o)) return false; } return true; };
  /** Of a sign the part that is drawn, not the empty edge of its box. */
  const drawn = (e, b) => {
    if (e.tagName !== "svg") return b;
    let x = 1e9, y = 1e9, r = -1e9, d = -1e9;
    for (const s of e.querySelectorAll("path,line,polyline,polygon,rect,circle,ellipse,text,image,use")) {
      const c = css(s); if (s.closest("defs,clipPath,mask,symbol") || c.display === "none" || (c.fill === "none" && c.stroke === "none")) continue;
      const q = s.getBoundingClientRect(), half = c.stroke === "none" ? 0 : 0.5; if (!q.width && !q.height) continue;
      x = Math.min(x, q.x - half); y = Math.min(y, q.y - half); r = Math.max(r, q.right + half); d = Math.max(d, q.bottom + half);
    }
    return r > x ? cross([x, y, r - x, d - y], b) ?? b : b;
  };

  const items = [], plain = [];
  const add = (e, kind, b, text) => { const seen = visible(e, b, kind === "text" && !e.matches("input")); if (seen) items.push({ e, kind, b: seen, full: b, text, name: name(e) }); };
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let t = walk.nextNode(); t; t = walk.nextNode()) {
    if (items.length >= 1500) { out.left = true; break; }
    const e = t.parentElement; if (!t.textContent.trim() || !e || e.closest("script,style,svg,noscript,textarea,select") || !there(e) || alpha(e) < 0.3) continue;
    const range = document.createRange(); range.selectNodeContents(t); let was = null;
    for (const q of range.getClientRects()) { if (q.width < 2 || (was && was.x === q.x && was.y === q.y)) continue; was = q; add(e, "text", [q.x, q.y, q.width, q.height], t.textContent.trim().replace(/\s+/g, " ").slice(0, 28)); }
  }
  const pen = new OffscreenCanvas(1, 1).getContext("2d");
  for (const e of document.querySelectorAll("button,svg,img,kbd,input,select,textarea,[role=button]")) {
    if (e.parentElement?.closest("svg") || !there(e) || alpha(e) < 0.3) continue;
    const q = e.getBoundingClientRect(), b = [q.x, q.y, q.width, q.height]; if (q.width < 4 || q.height < 4) continue;
    if (e.matches("svg,img")) { add(e, "sign", drawn(e, b), words(e)); continue; }
    if (e.matches("input,textarea,select")) {
      if (/^(checkbox|radio|range|color|file|hidden)$/.test(e.type)) { if (e.type !== "hidden") add(e, "sign", b, words(e)); continue; }
      const c = css(e), text = value(e) || e.placeholder || ""; add(e, "field", b, text.slice(0, 28)); pen.font = c.font;
      if (text && e.matches("input")) { const left = parseFloat(c.paddingLeft) + parseFloat(c.borderLeftWidth), room = q.width - left - parseFloat(c.paddingRight); add(e, "text", [q.x + left, q.y + q.height / 2 - 8, Math.min(room, pen.measureText(text).width), 16], text.slice(0, 28)); }
      continue;
    }
    if (framed(e)) add(e, e.matches("kbd") ? "key" : "button", b, words(e));
    else if (visible(e, b)) plain.push({ e, b, text: words(e), name: name(e) });   // a clear button lies on others only by its own sign and words
  }

  // ---- on each other
  const line = (a, b) => 4 * Math.max(LINE, Math.min(a.b[3], b.b[3]));
  const badge = (i) => { const c = css(i.e); return i.kind === "text" && i.text.length <= 4 && ground(i.e) && i.e.getBoundingClientRect().height <= 24 && /absolute|relative|fixed/.test(c.position + css(i.e.parentElement).position); };
  const host = (x, o) => badge(x) && x.e.parentElement.contains(o.e);   // a badge belongs on the sign it stands beside in the page, on no other
  const hits = [];
  for (let i = 0; i < items.length; i++) for (let j = i + 1; j < items.length; j++) {
    const a = items[i], b = items[j]; if ((a.kind === "text" && b.kind === "text") || a.e.contains(b.e) || b.e.contains(a.e)) continue;
    const c = cross(a.b, b.b); if (!c || c[2] < 2 || c[3] < 3) continue;
    const top = both(a.e, b.e), tb = top.getBoundingClientRect(); if (tb.height > line(a, b)) continue;   // a menu over a list has a tall common parent
    if (host(a, b) || host(b, a)) continue;
    const x = c[0] + c[2] / 2, y = c[1] + c[3] / 2, stack = at(x, y);
    let up = null, apart = false;
    for (const o of stack) {
      if (o.contains(a.e) && o.contains(b.e)) break;
      up ??= a.e === o || a.e.contains(o) || o.contains(a.e) ? a : b.e === o || b.e.contains(o) || o.contains(b.e) ? b : null;
      if (o !== a.e && o !== b.e && solid(o)) { const q = o.getBoundingClientRect(); if (q.height > 48 || q.top < tb.top - 4 || q.bottom > tb.bottom + 4) { apart = true; break; } }   // a hint or a small menu
    }
    if (apart) continue;
    up ??= b; const low = up === a ? b : a;
    if (low.kind !== "text" && within(up.b, low.b)) continue;   // a sign laid into a field or onto a button
    if (up.kind !== "text" && low.kind !== "text" && within(low.b, up.b)) continue;
    const parts = [0.02, 0.25, 0.5, 0.75, 0.98].map((k) => [low.b[0] + low.b[2] * k, low.b[1] + low.b[3] / 2]);
    if (!parts.some(([x, y]) => bare(low.e, x, y))) continue;   // wholly behind something solid: one is shown in place of the other
    hits.push({ up, low, c });
  }
  const inner = (h) => hits.some((o) => o !== h && (o.up === h.up || o.up.e.contains(h.up.e) || h.up.e === o.up.e) && (o.low === h.low || o.low.e.contains(h.low.e)) && (o.up.e !== h.up.e || o.low.e !== h.low.e) && (o.up.e.contains(h.up.e) && o.low.e.contains(h.low.e)));
  const told = (i) => ({ kind: i.kind, sel: i.name, text: i.text });
  for (const h of hits) if (!inner(h)) out.over.push({ up: told(h.up), low: told(h.low), by: [Math.round(h.c[2]), Math.round(h.c[3])], boxes: [h.up.b, h.low.b] });

  // ---- almost no room between
  /** A button of a few words with its own sign is one thing; one that holds a whole row is not. */
  const label = (e) => { const own = e.closest("button,[role=button],kbd,svg"); return own && items.filter((i) => i.kind === "text" && own.contains(i.e)).length < 2; };
  /** A page may show a small likeness of itself: there a px is less. */
  const scale = (e) => (e.offsetWidth ? Math.min(1, e.getBoundingClientRect().width / e.offsetWidth) : 1);
  const open = (i) => bare(i.e, i.b[0] + i.b[2] / 2, i.b[1] + i.b[3] / 2);
  for (let i = 0; i < items.length; i++) for (let j = i + 1; j < items.length; j++) {
    const a = items[i], b = items[j]; if (a.e.contains(b.e) || b.e.contains(a.e) || (a.kind === "button" && b.kind === "button")) continue;
    if (Math.min(a.b[1] + a.b[3], b.b[1] + b.b[3]) - Math.max(a.b[1], b.b[1]) < 0.5 * Math.min(a.b[3], b.b[3])) continue;
    const [l, r] = a.b[0] <= b.b[0] ? [a, b] : [b, a], gap = r.b[0] - l.b[0] - l.b[2]; if (gap < -2 || gap >= NEAR) continue;
    const top = both(a.e, b.e); if (gap >= NEAR * scale(top)) continue; if (top.getBoundingClientRect().height > 4 * LINE || label(top)) continue;
    if (a.kind === "text" && b.kind === "text" && (gap >= 2 || !/flex|grid/.test(css(top).display) || !/[\p{L}\p{N}]$/u.test(l.text) || !/^[\p{L}\p{N}]/u.test(r.text))) continue;
    if (!open(a) || !open(b)) continue;
    if ([a, b].some((x) => items.some((o) => o.kind === "sign" && host(x, o) && cross([o.b[0] - NEAR, o.b[1] - NEAR, o.b[2] + 2 * NEAR, o.b[3] + 2 * NEAR], ((q) => [q.x, q.y, q.width, q.height])(x.e.getBoundingClientRect()))))) continue;   // a badge on its own sign
    out.close.push({ left: told(l), right: told(r), gap: Math.round((gap / scale(top)) * 10) / 10, boxes: [l.b, r.b] });
  }

  // ---- the last line of a box in which almost all fits
  /** How many px at its lower end a mask fades. */
  const fade = (mask, high) => {
    if (!mask || /^linear-gradient\((to top|0deg|to left|to right|90deg|270deg)/.test(mask)) return 0;
    const m = /(?:calc\(100% - ([\d.]+)px\)|([\d.]+)%|([\d.]+)px)?, rgba\(\d+, \d+, \d+, 0\)( [^,]*)?\)$/.exec(mask); if (!m) return 0;
    return m[1] ? +m[1] : m[2] ? high * (1 - m[2] / 100) : m[3] ? high - m[3] : 16;
  };
  for (const e of document.querySelectorAll("body *")) {
    const c = css(e), mask = c.maskImage && c.maskImage !== "none" ? c.maskImage : ""; if (!mask && !/auto|scroll/.test(c.overflowY)) continue;
    const q = e.getBoundingClientRect(), miss = e.scrollHeight - e.clientHeight - e.scrollTop; if (q.height < 24 || miss < 0 || miss > NEARLY || !visible(e, [q.x, q.y, q.width, q.height]) || alpha(e) < 0.3) continue;
    const end = q.y + e.clientTop + e.clientHeight, texts = items.filter((i) => i.kind === "text" && e.contains(i.e) && i.full[1] < end);
    const last = texts.reduce((m, i) => (!m || i.full[1] + i.full[3] > m.full[1] + m.full[3] ? i : m), null); if (!last) continue;
    const under = last.full[1] + last.full[3] - end, size = fade(mask, q.height);
    const how = size > 2 && under > 3 - size ? "faded" : miss > 1 && under > 0.25 * last.full[3] ? "cut" : ""; if (!how) continue;
    out.last.push({ box: name(e), how, miss: Math.round(miss), text: last.text, boxes: [[q.x, q.y, q.width, q.height], last.b] });
  }

  // ---- a button alone in its line
  const buttons = [...items.filter((i) => i.kind === "button"), ...plain].filter((i) => i.e.textContent.trim() && i.b[3] < 60 && open(i));
  const same = (a, b) => Math.abs(a.b[1] + a.b[3] / 2 - b.b[1] - b.b[3] / 2) < 6, sort = (i) => i.e.tagName + (i.e.classList[0] ?? "");
  const apart = (e, p) => { for (let n = e.parentElement; n && n !== p; n = n.parentElement) if (framed(n) && n.getBoundingClientRect().height > 60) return true; return false; };   // in a tile of its own
  for (const i of buttons) {
    let p = i.e.parentElement; while (p && !buttons.some((o) => o !== i && p.contains(o.e))) p = p.parentElement;
    if (!p) continue;
    const mates = buttons.filter((o) => o !== i && p.contains(o.e) && sort(o) === sort(i)), above = mates.filter((o) => o.b[1] + o.b[3] <= i.b[1] + 2), low = Math.max(...above.map((o) => o.b[1])), row = above.filter((o) => Math.abs(o.b[1] - low) < 6 && !apart(o.e, p));
    if (p.getBoundingClientRect().height > 320 && i.b[1] - low - (row[0]?.b[3] ?? 0) > 40) continue;   // far away in a tall box: another matter
    const wraps = row[0]?.e.parentElement === i.e.parentElement && css(i.e.parentElement).flexWrap !== "nowrap";
    if (!row.length || (row.length < 2 && !wraps) || mates.some((o) => same(o, i)) || row.some((o) => Math.abs(o.b[0] - i.b[0]) < 2 && Math.abs(o.b[2] - i.b[2]) < 2)) continue;   // a column of equal ones is meant
    if (items.some((o) => o.kind === "text" && p.contains(o.e) && !buttons.some((x) => x.e.contains(o.e)) && Math.min(o.b[1] + o.b[3], i.b[1] + i.b[3]) - Math.max(o.b[1], i.b[1]) > 4)) continue;
    out.alone.push({ sel: i.name, text: i.text, above: row.map((o) => o.text), boxes: [i.b, ...row.slice(0, 5).map((o) => o.b)] });
  }
  back();
  return out;
};

/** Marks where the pointer changes something by the page's own style rules (`:hover`): rows, heads and tiles, not only controls.
 *  The answer names the rules that nobody can read. */
export const HOVERED = () => {
  const found = new Set(), dark = [];
  const split = (text) => { const out = [""]; let deep = 0; for (const c of text) { if (c === "(") deep++; if (c === ")") deep--; if (c === "," && !deep) out.push(""); else out[out.length - 1] += c; } return out; };
  const rules = (list, outer) => { for (const r of list) {
    const sel = r.selectorText ? (outer ? (r.selectorText.includes("&") ? r.selectorText.replaceAll("&", `:is(${outer})`) : `:is(${outer}) ${r.selectorText}`) : r.selectorText) : outer;
    if (r.selectorText?.includes(":hover")) for (const one of split(sel)) {
      const head = one.slice(0, Math.max(0, one.indexOf(":hover"))).replace(/:[\w-]+\([^()]*$/, "").trim().replace(/[>+~]$/, "$& *"); if (!head) continue;   // `.a:not(:hover)` too
      try { for (const e of document.querySelectorAll(head)) found.add(e); } catch { dark.push(one.trim().slice(0, 60)); }
    }
    if (r.cssRules) rules(r.cssRules, sel);
  } };
  for (const s of [...document.styleSheets, ...document.adoptedStyleSheets]) try { rules(s.cssRules, ""); } catch { dark.push(s.href ?? "a style sheet"); }
  for (const e of document.querySelectorAll("[data-look-row]")) e.removeAttribute("data-look-row");
  for (const e of found) { const b = e.getBoundingClientRect(); if (b.height <= innerHeight / 2 && e !== document.body) e.setAttribute("data-look-row", ""); }
  return dark;
};
