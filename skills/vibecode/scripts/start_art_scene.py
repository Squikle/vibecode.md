"""The source of the start picture: the scene as curves and shapes, turned into terminal cells.

Usage: python start_art_scene.py   writes start_art_cells.py.
Coordinates are pixels of a 10x20 cell. Solid shapes are sampled 8x16 times a cell; each cell gets the block glyph
and two averaged colours closest to its samples, so an edge takes a mix of both. Thin lines are one glyph a cell.
Back to front: the triangle's echoes, the sun, the triangle, the palms, the underline, the word, the sparks of the
two burning letter tops, the dotted hills, the specks, the glow.
"""
import math, pathlib, random, sys

BG = (13, 10, 20)
CYAN, MAGENTA, PINK, HOT = (24, 240, 255), (255, 34, 188), (255, 112, 214), (255, 60, 150)
VIOLET, PURPLE, BLUE = (158, 88, 240), (112, 56, 184), (64, 128, 255)
CW, CH, SX, SY = 10, 20, 8, 16  # a cell in pixels and in samples
PX, PY = CW / SX, CH / SY


def mix(a, b, t):
    t = max(0.0, min(1.0, t))
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def ramp(stops, t):
    t = max(0.0, min(1.0, t)) * (len(stops) - 1)
    i = min(int(t), len(stops) - 2)
    return mix(stops[i], stops[i + 1], t - i)


def smooth(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def bezier(pts, n):
    """n+1 points of a quadratic or cubic curve."""
    out = []
    for k in range(n + 1):
        level = list(pts)
        while len(level) > 1:
            level = [tuple(a + (b - a) * k / n for a, b in zip(p, q)) for p, q in zip(level, level[1:])]
        out.append(level[0])
    return out


class Canvas:
    def __init__(self, cols, rows):
        self.cols, self.rows, self.w, self.h = cols, rows, cols * SX, rows * SY
        self.samples = [None] * (self.w * self.h)  # (group, rgb)
        self.chars = {}  # (col, row) -> (line glyph, rgb)

    # --- shapes: each returns the set of sample indexes it covers ---
    def disc(self, out, x, y, r):
        for j in range(max(0, int((y - r) / PY)), min(self.h, int((y + r) / PY) + 2)):
            dy = (j + .5) * PY - y
            if abs(dy) > r:
                continue
            half = math.sqrt(r * r - dy * dy)
            a, b = max(0, int(math.ceil((x - half) / PX - .5))), min(self.w - 1, int((x + half) / PX - .5))
            out.update(range(j * self.w + a, j * self.w + b + 1))

    def stroke(self, pts):
        """A brush stroke through (x, y, radius) points, smoothed."""
        out = set()
        ext = [pts[0]] + pts + [pts[-1]]
        for p0, p1, p2, p3 in zip(ext, ext[1:], ext[2:], ext[3:]):
            n = max(2, int(math.dist(p1[:2], p2[:2]) / 1.5))
            for k in range(n + 1):
                t = k / n
                x, y = (.5 * (2 * p1[i] + (p2[i] - p0[i]) * t + (2 * p0[i] - 5 * p1[i] + 4 * p2[i] - p3[i]) * t * t
                              + (3 * p1[i] - p0[i] - 3 * p2[i] + p3[i]) * t ** 3) for i in (0, 1))
                self.disc(out, x, y, p1[2] + (p2[2] - p1[2]) * t)
        return out

    def polygon(self, pts):
        out = set()
        for j in range(self.h):
            y = (j + .5) * PY
            xs = sorted(x0 + (y - y0) / (y1 - y0) * (x1 - x0)
                        for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]) if (y0 <= y) != (y1 <= y))
            for a, b in zip(xs[::2], xs[1::2]):
                i0, i1 = max(0, int(math.ceil(a / PX - .5))), min(self.w - 1, int(b / PX - .5))
                out.update(range(j * self.w + i0, j * self.w + i1 + 1))
        return out

    def shifted(self, mask, dx, dy):
        di, dj, out = round(dx / PX), round(dy / PY), set()
        for n in mask:
            j, i = divmod(n, self.w)
            if 0 <= i + di < self.w and 0 <= j + dj < self.h:
                out.add((j + dj) * self.w + i + di)
        return out

    def grown(self, mask, r):
        edge = [n for n in mask if any(m not in mask for m in (n - 1, n + 1, n - self.w, n + self.w))]
        out = set(mask)
        for n in edge:
            j, i = divmod(n, self.w)
            self.disc(out, (i + .5) * PX, (j + .5) * PY, r)
        return out

    def paint(self, mask, group, colour):
        """`colour` is an rgb or a function of (x, y)."""
        for n in mask:
            j, i = divmod(n, self.w)
            self.samples[n] = (group, colour((i + .5) * PX, (j + .5) * PY) if callable(colour) else colour)
        self.wipe(mask, .08)

    def clear(self, mask):
        """The dark edge around a shape that is in front."""
        for n in mask:
            self.samples[n] = None
        self.wipe(mask, .4)

    def wipe(self, mask, least):
        for c, r in {((n % self.w) // SX, (n // self.w) // SY) for n in mask}:
            if (c, r) in self.chars:
                cover = sum((r * SY + j) * self.w + c * SX + i in mask for j in range(SY) for i in range(SX))
                if cover > least * SX * SY:
                    self.chars.pop((c, r), None)

    # --- thin lines: one line glyph a cell ---
    def put(self, c, r, glyph, colour):
        if 0 <= c < self.cols and 0 <= r < self.rows:
            self.chars[(c, r)] = (glyph, colour)

    def triangle(self, left, top, n, colours):
        """An inverted triangle n rows high and 2n wide: the one slope a line glyph draws unbroken."""
        tone = lambda c: ramp(colours, (c - left) / (2 * n - 1))
        for c in range(left, left + 2 * n):
            self.put(c, top, "\u2581", tone(c))
        for i in range(n):
            self.put(left + i, top + 1 + i, "\u2572", tone(left + i))
            self.put(left + 2 * n - 1 - i, top + 1 + i, "\u2571", tone(left + 2 * n - 1 - i))


# The block glyphs as (glyph, part, arg): a part is a sum of quarter cells, of the lower sample rows or the left columns.
BLOCKS = [(glyph, "q", bits) for bits, glyph in enumerate(" ▘▝▀▖▌▞▛▗▚▐▜▄▙▟") if bits]
BLOCKS += [(glyph, "low", k) for k, glyph in zip((1, 2, 3, 5, 6, 7), "▁▂▃▅▆▇")]
BLOCKS += [(glyph, "left", k) for k, glyph in zip((1, 2, 3, 5, 6, 7), "▏▎▍▋▊▉")]
ALL = SX * SY
BLANK = (" ", None, None)
FLAT = 40  # a cell stays one colour unless a shape takes this much squared error a sample away


def near_night(colour):
    return max(abs(a - b) for a, b in zip(colour, BG)) <= 7


def mean(colours):
    return tuple(round(sum(c[k] for c in colours) / len(colours)) for k in range(3))


def samples_of(canvas, c, r):
    return [canvas.samples[(r * SY + j) * canvas.w + c * SX + i] for j in range(SY) for i in range(SX)]


def fit(rgb):
    """(glyph, fg, bg) closest to a cell's samples: two averaged colours, so an edge takes a mix of both."""
    first = rgb[0]
    if all(v == first for v in rgb):
        return (" ", None, None) if near_night(first) else ("█", first, None)
    cols, rows, quads = [[0, 0, 0] for _ in range(SX)], [[0, 0, 0] for _ in range(SY)], [[0, 0, 0] for _ in range(4)]
    for n, v in enumerate(rgb):
        j, i = divmod(n, SX)
        for part in (cols[i], rows[j], quads[j * 2 // SY * 2 + i * 2 // SX]):
            part[0] += v[0]
            part[1] += v[1]
            part[2] += v[2]
    total = [sum(q[k] for q in quads) for k in range(3)]
    flat = sum(t * t for t in total) / ALL
    best = None
    for glyph, kind, arg in BLOCKS:
        if kind == "q":
            parts = [quads[b] for b in range(4) if arg >> b & 1]
            n = len(parts) * ALL // 4
        else:
            parts = rows[SY - 2 * arg:] if kind == "low" else cols[:arg]
            n = arg * ALL // 8
        inside = [sum(p[k] for p in parts) for k in range(3)]
        rest = [t - v for t, v in zip(total, inside)]
        score = sum(v * v for v in inside) / n + (sum(v * v for v in rest) / (ALL - n) if n < ALL else 0)
        if best is None or score > best[0] + .5:
            fg = tuple(round(v / n) for v in inside)
            bg = tuple(round(v / (ALL - n)) for v in rest) if n < ALL else BG
            if kind != "q" and near_night(fg) and not near_night(bg):
                continue  # the night stays the terminal's own: these glyphs have no counterpart to swap with
            best = (score, glyph, fg, bg, kind, arg)
    score, glyph, fg, bg, kind, arg = best
    if score - flat < FLAT * ALL:
        colour = tuple(round(t / ALL) for t in total)
        return (" ", None, None) if near_night(colour) else ("█", colour, None)
    if near_night(fg):
        if near_night(bg):
            return " ", None, None
        glyph, fg, bg = BLOCKS[(15 - arg) - 1][0], bg, fg
    return glyph, fg, None if near_night(bg) else bg


def mask_of(kind, arg):
    def inside(i, j):
        if kind == "q":
            return arg >> (j * 2 // SY * 2 + i * 2 // SX) & 1
        return j >= SY - 2 * arg if kind == "low" else i < arg
    return sum(1 << n for n in range(ALL) if inside(n % SX, n // SX))


HARD = [(" ", "q", 0, 0), ("\u2588", "q", 15, (1 << ALL) - 1)] + [(g, k, a, mask_of(k, a)) for g, k, a in BLOCKS if a != 15 or k != "q"]
WEIGHT = (13, 10, 11)  # letter, shadow, what lies behind: the letter wins a cell three want, then the gap


def lettered(got):
    """A cell of the word or its shadow: two of letter, shadow and backdrop, none averaged into another."""
    masks, own = [0, 0, 0], ([], [], [])
    for n, v in enumerate(got):
        which = 0 if v and v[0] == "word" else 1 if v and v[0] == "edge" else 2
        masks[which] |= 1 << n
        if v:
            own[which].append(v[1])
    colours = [mean(own[0]) if own[0] else None, MAGENTA,
               mean(own[2]) if len(own[2]) * 2 > masks[2].bit_count() else None]  # None is the night
    if not own[0] and len(own[1]) < .3 * ALL:
        masks[1], masks[2] = 0, masks[1] | masks[2]  # a chip of shadow alone in a cell reads as a loose pink square
    present = [i for i in range(3) if masks[i]]
    best = (-1, " ", None, None)
    for glyph, kind, arg, shape in HARD:
        for a in present:
            for b in present:
                gain = WEIGHT[a] * (masks[a] & shape).bit_count() + WEIGHT[b] * (masks[b] & ~shape).bit_count()
                if gain <= best[0]:
                    continue
                fg, bg, used = colours[a], colours[b], glyph
                if shape == 0:
                    fg = None
                elif shape == (1 << ALL) - 1:
                    bg = None
                elif fg is None:  # the night stays the terminal's own: only a quadrant has a counterpart to swap with
                    if kind != "q" or bg is None:
                        continue
                    used, fg, bg = BLOCKS[(15 - arg) - 1][0], bg, None
                if shape and fg is None:
                    used = " "
                best = (gain, used, fg, bg)
    _, glyph, fg, bg = best
    if glyph == " " and bg:
        return "\u2588", bg, None
    return glyph, fg, bg


def cell(canvas, c, r):
    """(glyph, fg, bg) of one cell; None is the terminal's own background."""
    got = samples_of(canvas, c, r)
    covered = sum(s is not None for s in got)
    if (c, r) in canvas.chars:
        if covered < .15 * ALL:
            return (*canvas.chars[(c, r)], None)
        sun = [s[1] for s in got if s and s[0] == "sun"]
        if len(sun) == covered:
            glyph, fg = canvas.chars[(c, r)]
            return glyph, fg, mean(sun) if len(sun) > .5 * ALL else None
    if any(s and s[0] in ("word", "edge") for s in got):
        return lettered(got)
    return fit([s[1] if s else BG for s in got])


# --- the word ---
# Strokes per letter: (x, up, radius) with the baseline at 0, x-height 100.
LETTERS = {
    "V": (157, []),  # two straight strokes of its own: V_STEMS
    "i": (34, [[(17, 104, 11), (12.5, 54, 12.5), (8, 4, 11)],
               [(18, 140, 9), (24, 152, 12)]]),
    "b": (76, [[(23, 174, 9), (15.5, 90, 12), (8, 6, 11)],
               [(10, 66, 7), (38, 96, 10), (66, 82, 12), (68, 40, 13), (46, 6, 11), (10, 6, 9)]]),
    "e": (76, [[(14, 50, 7), (42, 54, 8), (68, 62, 9), (62, 92, 11), (38, 100, 10), (14, 80, 12),
                (8, 42, 14), (22, 10, 12), (48, 2, 10), (66, 8, 6)]]),
    "c": (70, [[(70, 78, 4), (58, 96, 10), (36, 100, 10), (14, 80, 12), (8, 42, 14), (22, 10, 12),
                (48, 2, 10), (64, 8, 6)]]),
    "o": (76, [[(44, 100, 9), (16, 86, 12), (8, 46, 14), (18, 10, 11), (42, 1, 10), (64, 16, 12), (72, 56, 13),
                (60, 92, 10), (40, 101, 8)]]),
    "d": (82, [[(66, 80, 8), (44, 100, 9), (16, 82, 12), (8, 44, 14), (20, 10, 11), (44, 4, 9), (68, 28, 7)],
               [(84, 174, 9), (77, 89, 12), (70, 4, 12)]]),
    ".": (30, [[(11, 13, 18), (17, 18, 18)]]),
    "m": (116, [[(14, 100, 9), (11, 51, 12), (8, 2, 10.5)],
                [(14, 68, 7), (36, 98, 9.5), (57, 88, 11.5), (58, 56, 12), (56, 30, 12), (54, 2, 10)],
                [(58, 68, 7), (82, 98, 9.5), (102, 84, 11.5), (102, 55, 12), (100, 29, 12), (98, 2, 10)]]),
}


def word_layout(left, right, space):
    """Per letter: (letter, origin x, t along the word), and the scale of x."""
    total = sum(LETTERS[ch][0] for ch in "Vibecode.md") + space * 10 + 38
    s, x, out = (right - left) / total, left, []
    for ch in "Vibecode.md":
        x += 8 * s if ch == "." else 0
        out.append((ch, x, (x - left) / (right - left)))
        x += (LETTERS[ch][0] + space + (30 if ch == "." else 0)) * s
    return s, out


# The hills: outlines of fine dots (braille), a far and a near ridge a side, as (column, rows above the bottom) of 116x19.
RIDGES = (
    (((0, 3.4), (4, 6.6), (7, 4.8), (10, 5.6), (16, 2.4), (21, 3.9), (26, 2.0), (32, 3.1), (39, .6), (44, 1.4), (49, 0)),
     ((0, 1.4), (3, 3.0), (8, 1.0), (13, 3.2), (18, .9), (23, 2.2), (29, .4), (35, 1.3), (41, 0))),
    (((78, 0), (85, 2.2), (90, 1.2), (97, 4.6), (101, 3.0), (108, 6.8), (112, 4.6), (116, 5.6)),
     ((76, 0), (83, 1.6), (88, .5), (94, 2.6), (100, .8), (105, 3.4), (109, 1.8), (116, 3.0))),
)
LEFT_BLOCK = (28, 5)
LEFT_RIDGES = ((((0, 1.4), (4, 3.6), (7, 2.3), (9, 3.0), (13, 1.0), (19, 4.4), (22, 2.4), (24, 3.0), (28, 3.8)),
                ((0, .4), (6, 1.9), (11, .3), (16, 2.2), (21, .7), (25, 2.0), (28, 1.5))),)
DOTS = ((1, 2, 4, 64), (8, 16, 32, 128))


def hills(cols, rows, ridges=RIDGES, kx=0, ky=0):
    """{(column, row): (braille, colour)}: each ridge one dot thick, unbroken, with dotted falls under its peaks."""
    out, kx, ky = {}, kx or cols / 116, ky or rows / 19
    for pair in ridges:
        for near, ridge in enumerate(pair):
            pts = [(x * kx * 2, rows * 4 - 1 - up * ky * 4) for x, up in ridge]
            peaks = {round(x) for (_, a), (x, y), (_, b) in zip(pts, pts[1:], pts[2:]) if y < a and y < b}
            last = None
            for x in range(max(0, round(pts[0][0])), min(cols * 2, round(pts[-1][0]) + 1)):
                (x0, y0), (x1, y1) = next((a, b) for a, b in zip(pts, pts[1:]) if x <= b[0] + .5)
                y = round(y0 + (y1 - y0) * (x - x0) / max(1, x1 - x0))
                run = range(y, y + 1) if last is None or abs(y - last) < 2 else range(min(y, last + 1), max(y, last - 1) + 1)
                fall = range(y + 3, rows * 4, 2 if x in peaks else 3) if x in peaks or (not near and x % 7 == 3) else ()
                last = y
                for d in (*run, *fall):
                    if 0 <= d < rows * 4:
                        high = 1 - d / (rows * 4)
                        colour = ramp(((168, 92, 236), (132, 116, 255), (84, 160, 255), (130, 214, 255)), high * 2.6 + (.1 if near else -.1))
                        if d in fall:
                            colour = mix(colour, BG, .3)
                        at = (x // 2, d // 4)
                        out[at] = (chr((ord(out[at][0]) if at in out else 0x2800) | DOTS[x % 2][d % 4]), colour)
    return out


# The two crowns, leaf by leaf from the hub, back to front: (tone, half width, the two bend points, the tip), in layout
# pixels. Uneven on purpose, as in a light wind: long leaves low on the near one's left, one standing, two to the right.
NEAR_CROWN = (
    ("back", 19, (-30, -54), (-106, -70), (-172, 8)), ("back", 14, (2, -40), (14, -70), (-38, -72)),
    ("back", 18, (28, -54), (84, -72), (128, -18)), ("mid", 15, (34, -14), (68, 4), (72, 66)),
    ("front", 18, (-54, -16), (-134, -8), (-158, 92)),
)
FAR_CROWN = (
    ("back", 17, (-14, -52), (-52, -76), (-96, -46)), ("back", 13, (-4, -36), (-4, -66), (24, -80)),
    ("mid", 18, (32, -42), (84, -44), (112, 12)), ("mid", 15, (-32, -14), (-62, -8), (-70, 40)),
)
SUNLIT = ((214, 128, 216), (255, 170, 118), (255, 226, 96))  # violet to yellow by way of rose, never a brown


# The stars, notes and the d's sparks of the approved picture, kept as data so a change elsewhere moves none of them:
# per size `column,row,glyph,rrggbb`.
SPECKS = {
    'full': (
        "4,0,✦,e766c3 95,0,·,b61b8a 101,0,▘,7241ae 104,0,▘,5154c8 108,0,▝,7d3ebc 109,0,▘,6140b9 112,0,·,584c81 "
        "113,0,✦,6d5fa0 4,1,˙,b61b8a 7,1,✦,6d5fa0 8,1,▘,b61b8a 18,1,·,584c81 106,1,▀,644ed5 107,1,▗,4f5cd1 "
        "110,1,·,b61b8a 112,1,♪,9e58f0 6,2,·,a6a5b8 20,2,·,b6519c 23,2,·,b61b8a 99,2,▗,584c81 105,2,▞,4d62da "
        "107,2,▌,496de8 111,2,·,7241ae 2,3,⋆,17d9e8 5,3,˙,584c81 25,3,·,15abb8 44,3,▘,584c81 46,3,·,b6519c "
        "105,3,▞,9b55ea 106,3,▌,645cf1 107,3,▞,9d56ee 36,5,▘,7241ae 112,6,▪,6d5fa0 5,7,✦,17d9e8 34,7,·,7241ae "
        "46,7,·,584c81 55,7,·,7241ae 59,7,✦,e720ab 3,8,·,7241ae 52,8,·,a6a5b8 113,8,·,584c81 1,9,·,7241ae "
        "83,9,✦,6d5fa0 3,10,·,b61b8a 4,10,·,b6519c 7,13,·,584c81 1,14,·,15abb8 34,15,·,b61b8a 73,16,·,15abb8 "
        "77,16,·,7241ae 95,16,⋆,9050da 99,16,·,a6a5b8 43,17,·,15abb8 58,17,·,15abb8 68,17,·,a6a5b8 73,17,▗,7241ae "
        "101,17,·,a6a5b8 23,18,·,584c81 32,18,·,b6519c 44,18,▪,e720ab "),
    'side': (
        "5,0,·,584c81 7,0,·,15abb8 82,0,▘,7337ab 83,0,▝,534ab9 84,0,▝,6242be 1,1,·,b6519c 3,1,·,a6a5b8 "
        "6,1,·,584c81 83,1,▗,4f5cd1 86,1,♪,9e58f0 13,2,✦,e766c3 82,2,▐,6452de 83,2,▌,6454e3 3,3,♪,18f0ff "
        "14,3,˙,7241ae 32,3,▗,7241ae 38,3,·,a6a5b8 74,3,▘,15abb8 82,3,▚,9853e7 83,3,▀,6462fc 24,4,·,7241ae "
        "87,4,·,b61b8a 3,5,·,15abb8 32,5,·,15abb8 35,5,·,a6a5b8 38,5,·,15abb8 85,5,✦,6d5fa0 36,6,˙,b6519c "
        "5,7,·,7241ae 3,8,·,b6519c 41,8,·,7241ae 42,8,·,b6519c 47,8,·,584c81 4,9,·,7241ae 51,14,·,a6a5b8 "
        "51,16,·,584c81 54,16,·,584c81 60,16,·,b6519c 71,16,·,584c81 76,16,▗,15abb8 44,17,·,b61b8a 51,17,˙,b61b8a "
        "59,17,·,7241ae 14,18,·,b6519c 29,18,▗,b61b8a 31,18,▘,584c81 "),
    'compact': (
        "71,0,▖,5251c2 72,0,▝,6347c8 73,0,▗,7337ab 75,0,♪,9e58f0 71,1,▚,6452de 72,1,▌,6454e3 2,2,♪,18f0ff "
        "13,2,·,7241ae 71,2,▞,437af8 72,2,▀,6464ff 4,3,·,584c81 28,3,▘,b6519c 30,3,·,584c81 34,3,▗,b61b8a "
        "43,4,·,15abb8 2,7,·,b61b8a 76,8,⋆,6d5fa0 48,11,⋆,9050da 52,11,⋆,9050da 23,12,·,15abb8 25,12,▪,d2d2e8 "
        "42,12,·,7241ae 46,12,·,584c81 73,12,▗,584c81 "),
}


# The palms' colours: trunk dark to lit, the trunk's sunny rim, leaves from back to front.
PALM = {"dark": (46, 22, 98), "mid": (92, 48, 170), "lit": (150, 94, 236), "rim": (255, 144, 78), "sun": (255, 196, 110),
        "rose": (232, 88, 172), "back": ((136, 86, 224), (80, 42, 156)), "mid_leaf": ((168, 114, 244), (104, 58, 194)),
        "front": ((190, 144, 252), (124, 74, 214))}
FAR = .34  # how far the farther palm fades to the night
# The V: two broad straight strokes on one flat foot, as (top x, up, width), (foot x, up, width).
V_STEMS = (((-64, 232, 49), (52, -5, 44)), ((138, 218, 35), (82, -5, 42)))
SHADOW = (5, 5)  # the drop shadow: one step down and to the right, the same under every letter and the line
V_CUT, CHIP = 164, 1.7  # where the V's left branch breaks off, and how steeply the break slants


def scene(cols, rows):
    canvas, kx, ky = Canvas(cols, rows), cols / 116, rows / 19  # laid out for 116x19 and scaled
    k = min(kx, ky)
    W, H = cols * CW, rows * CH

    def at(*pts):
        return [(x * kx, y * ky) for x, y in pts]

    left, right = (18 if cols == 90 else 66) * kx, 1034 * kx  # beside the text the word takes the free room at its left
    base = lambda x: (324 - 58 * math.sin(math.pi / 2 * max(0, min(1, (x - left) / (right - left))))) * ky
    scale, placed = word_layout(left, right, 17 if cols >= 116 else 19 if cols >= 90 else 22)
    weight = 1.02 if cols >= 116 else .97 if cols >= 90 else .8  # the small word keeps its holes open

    def place(ch_x, t, px, up):
        """A letter's local point on the bent, slanted baseline; the near (left) letters are the taller."""
        x = ch_x + (px + .24 * up) * scale
        slope = (base(ch_x + 40 * kx + 5) - base(ch_x + 40 * kx - 5)) / 10
        return x, base(ch_x) + slope * px * scale - up * ky * (1.08 - .14 * smooth(t * 1.4))

    word, dot_x, burning = set(), 0, []
    v_size = 1 if cols >= 116 else .93
    for ch, x0, t in placed:
        for number, stem in enumerate(V_STEMS if ch == "V" else ()):
            (xt, ut, wt), (xf, uf, wf) = stem
            corners = [(xt - wt / 2, ut), (xt + wt / 2, ut), (xf + wf / 2, uf), (xf - wf / 2, uf)]
            shape = canvas.grown(canvas.polygon([place(x0, t, 78 + (px - 78) * v_size, uf + (up - uf) * v_size)
                                                 for px, up in corners]), 2.5 * k)
            word |= shape
            if not number:
                burning.append((shape, t, V_CUT * v_size, True))
        for number, stroke in enumerate(LETTERS[ch][1]):
            pts = []
            if ch == "d" and t > .8 and number == 1:
                stroke = [(86, 204, 9), (78, 104, 12), (70, 4, 12)]  # the last d stands taller, to burn
            for n, (px, up, r) in enumerate(stroke):
                end = n in (0, len(stroke) - 1)
                r = r * (1 - .22 * smooth(t) if end else 1.0)  # the right half is the sharper brush
                pts.append((*place(x0, t, px, up), max(2.6, r * k * weight)))
            shape = canvas.stroke(pts)
            word |= shape
            if ch == "d" and t > .8 and number == 1:
                burning.append((shape, t, 178, False))
        if ch == ".":
            dot_x = place(x0, t, 13, 12)[0]

    # two letter tops burn away: a ragged piece is cut off, and the letter glows blue to purple under the cut
    heat, sources, v_heat = {}, [], set()
    for shape, t, top, v in burning:
        jitter, gone = {}, set()
        edge = random.Random(5 if v else 1221)
        glow = 44 if v else 34
        points = {}
        for n in shape:
            j, i = divmod(n, canvas.w)
            x, y = (i + .5) * PX, (j + .5) * PY
            points[n] = (i, j, x, (base(x) - y) / (ky * (1.08 - .14 * smooth(t * 1.4))))
        high = [x for _, _, x, up in points.values() if up > top - 50]
        cx = sum(high) / len(high)
        for n, (i, j, x, up) in points.items():
            slant = CHIP * (cx - x) / kx if v else 0  # the V breaks off diagonally, lower on its outer side
            cell_ = (i // 3, j // 6) if v else (i // 4, j // 8)
            over = up - top + slant + jitter.setdefault(cell_, edge.uniform(-16, 16) if v else edge.uniform(-13, 13))
            if over > 0:
                gone.add(n)
            elif over > -glow:
                heat[n] = 1 + over / glow
                if v:
                    v_heat.add(n)
        word -= gone
        ends = [((n % canvas.w + .5) * PX, (n // canvas.w + .5) * PY) for n in shape - gone
                if heat.get(n, 0) > .6]
        sources.append((min(x for x, _ in ends), max(x for x, _ in ends), min(y for _, y in ends)))

    # the triangle: inverted, in three layers; the dim ones stand behind the sun
    n = round(16 * ky)
    lx = round(47 * kx) - n
    canvas.triangle(lx - round(6 * kx), 0, n, ((40, 104, 190), (70, 60, 160), (116, 36, 130)))
    canvas.triangle(lx + round(6 * kx), 2, n, ((40, 130, 196), (104, 60, 166), (170, 30, 130)))

    # the sun: hard stripes, the gaps thicker toward the bottom
    sx, sy, sr = dot_x + 70 * kx, 90 * ky, 86 * k
    ball = set()
    canvas.disc(ball, sx, sy, sr)
    first = round(80 * ky / CH)  # each gap starts a cell row: a cell then holds two bands, so the stripes stay crisp
    for row, gap in zip(range(first, first + 4), (5, 5, 7.5, 10)):
        ball -= canvas.polygon([(0, row * CH), (W, row * CH), (W, row * CH + gap), (0, row * CH + gap)])
    canvas.clear(canvas.grown(ball, 5 * k))
    canvas.paint(ball, "sun", lambda x, y: ramp(((255, 238, 100), (255, 184, 48), (255, 112, 70), (255, 40, 140)),
                                                 (y - sy + sr) / (2 * sr)))

    canvas.triangle(lx, 1, n, (CYAN, (100, 150, 255), VIOLET, MAGENTA))

    # the palms: from the dot, one leaning left, one right; violet, the trunks lit orange on the sunny side
    def fade(rgb, t):
        return tuple(mix(c, BG, t) for c in rgb) if isinstance(rgb[0], tuple) else mix(rgb, BG, t)

    faded = {name: fade(rgb, FAR * (.6 if name in ("rim", "sun") else 1)) for name, rgb in PALM.items()}

    def trunk(shape, tone, sunny_right, foot_y, top_y, whole=None):
        """Dark purple at the foot, violet above, a ring every second row; the sunny edge turns rose, then orange by the crown."""
        span = {}
        for m in shape:
            j, i = divmod(m, canvas.w)
            lo, hi = span.get(j, (i, i))
            span[j] = (min(lo, i), max(hi, i))

        def height(y):
            return (foot_y - y) / (foot_y - top_y)

        def body(x, y):
            lo, hi = span[int(y / PY)]
            across = (x / PX - .5 - lo) / max(1, hi - lo)
            colour = ramp((tone["dark"], tone["mid"], tone["lit"]), (across if sunny_right else 1 - across) * .65 + .4 * height(y))
            return mix(colour, BG, .3) if int(y / CH) % 2 else colour

        def rim(x, y):
            return ramp((tone["mid"], tone["mid"], tone["lit"], tone["rose"], tone["rim"], tone["rim"], tone["sun"]), height(y))

        canvas.clear(canvas.grown(shape, 7 * k) - (whole or shape))  # the dark edge never cuts the trunk itself
        canvas.paint(shape, "body", body)
        canvas.paint(shape - canvas.shifted(shape, (-12 if sunny_right else 12) * k, 0), "rim", rim)

    def curved(foot, ctrl, top, width):
        path = bezier([foot, ctrl, top], 24)
        return canvas.stroke([(x, y, (width - width * .38 * n / 24) * k) for n, (x, y) in enumerate(path)])

    def leaf(hub, half, bends, side, size):
        """A long arched frond: one blade, widest in the middle, pointed, two soft notches below; returns it and its upper half."""
        path = bezier([hub] + [(hub[0] + x * size * kx, hub[1] + y * size * ky) for x, y in bends], 48)
        upper, lower = [], []
        for n, (x, y) in enumerate(path):
            (ax, ay), (bx, by) = path[max(0, n - 1)], path[min(48, n + 1)]
            length = math.hypot(bx - ax, by - ay) or 1
            nx, ny = -side * (by - ay) / length, side * (bx - ax) / length  # points out of the arch's upper side
            w = half * size * k * (1 if cols >= 90 else .95) * math.sin(math.pi * (.1 + .9 * n / 48))
            notch = max(0, max(1 - abs(n - at) / 4 for at in (22, 34))) if cols >= 90 else 0
            upper.append((x + nx * w * .8, y + ny * w * .8))
            lower.append((x - nx * w * (1 - .55 * notch), y - ny * w * (1 - .55 * notch)))
        return canvas.polygon(upper + lower[::-1]), canvas.polygon(upper + path[::-1])

    halo = canvas.grown(ball, 9 * k)

    def crown(leaves, hub, tone, size, light):
        for name, half, *bends in leaves:
            side = -1 if bends[-1][0] > 0 else 1
            whole, top = leaf(hub, half, bends, side, size)
            high, low = tone["mid_leaf" if name == "mid" else name]
            sun = {m for m, v in enumerate(canvas.samples) if v and v[0] == "sun"}
            canvas.clear(canvas.grown(whole, 4 * k) - whole - halo)  # no edge at the sun: three colours a cell read brown
            canvas.paint(whole, "crown", low if cols >= 90 else high)  # one tone a leaf when small: two smudge
            canvas.paint(top & whole, "crown", high)
            canvas.paint(whole & sun, "crown", tone["dark"])  # a dark silhouette against the sun: two colours, no brown
            if name != "front":  # the sun's light along the upper leaves' top edge, strongest near it
                full = {}  # light only the cells the leaf fills: a dimmed yellow reads olive
                for m in whole:
                    at = (m % canvas.w // SX, m // canvas.w // SY)
                    full[at] = full.get(at, 0) + 1
                edge = {m for m in whole - sun - canvas.shifted(whole, 0, 13 * k)
                        if full[m % canvas.w // SX, m // canvas.w // SY] > .45 * ALL}
                canvas.paint(edge, "crown", lambda x, y: ramp(
                    (high,) + light, 1 - (math.hypot(x - sx, y - sy) - sr * 1.3) / (sr * 1.05)))
        knot = set()
        canvas.disc(knot, hub[0], hub[1] + 3 * ky, 13 * size * k)
        canvas.paint(knot, "crown", tone["back"][0])

    size = 1 if cols >= 90 else .94
    wide = cols >= 116  # the narrower pictures keep the far palm off the sun
    near_crown = (dot_x - 92 * kx, 72 * ky)
    far_crown = (dot_x + (230 if wide else 236) * kx, (94 if wide else 92) * ky)
    near = curved((dot_x + 24 * kx, H + 6), (dot_x + 84 * kx, 172 * ky), near_crown, 15.5)
    far = curved((dot_x + 48 * kx, H + 6), (dot_x + 154 * kx, 240 * ky), far_crown, 12.5)
    trunk(far, faded, False, H, far_crown[1])
    crown(FAR_CROWN, far_crown, {n: fade(v, FAR * .55) for n, v in PALM.items()}, .86 * size,
          SUNLIT[:2])  # no yellow on the far one: faded it reads olive
    trunk(near, PALM, True, H, near_crown[1])
    crown(NEAR_CROWN, near_crown, PALM, size, SUNLIT)

    # the underline: one brush stroke, thin at its left end, over its shadow. Its foot sits only where a cell can hold
    # line over shadow (or the cell border), so no cell holds line, shadow and night and the pink edge stays unbroken.
    curve = bezier(at((12, 379), (270, 332), (730, 296), (1112, 302)), 48)
    under, shade = set(), set()
    for c in range(cols):
        x = (c + .5) * CW
        seg = next(((a, b) for a, b in zip(curve, curve[1:]) if a[0] <= x <= b[0]), None)
        if not seg:
            continue
        (x0, y0), (x1, y1) = seg
        row, part = divmod(y0 + (y1 - y0) * (x - x0) / (x1 - x0) + 5, CH)
        part = 0 if part < 5 else 10 if part < 10 else min(15, round(part / 2.5) * 2.5) if part < 17.5 else CH
        bottom = row * CH + part
        thick = max(part if part < CH else 0, 7.5 if x < curve[0][0] + 80 * kx else 15)
        for mask, top, low in ((under, bottom - thick, bottom),
                               (shade, bottom, (row + 1) * CH if 0 < part < CH else bottom + CH / 2)):
            mask |= canvas.polygon([(c * CW, top), ((c + 1) * CW, top), ((c + 1) * CW, low), (c * CW, low)])
    canvas.clear(canvas.grown(under | shade, 6 * k) - under - shade)
    canvas.paint(under, "word", lambda x, y: mix((160, 236, 255), CYAN, x / (500 * kx)))
    canvas.paint(shade, "edge", MAGENTA)

    # in front of the underline; the word, drawn next, still covers them
    for whole, tone, top in ((far, faded, far_crown[1]), (near, PALM, near_crown[1])):
        low = {m for m in whole if (m // canvas.w + .5) * PY > base((m % canvas.w + .5) * PX) - 10 * ky}
        trunk(low, tone, tone is PALM, H, top, whole)

    edge = canvas.shifted(word, *SHADOW) - word
    both = word | edge
    canvas.clear(canvas.grown(both, 6.5 * k) - both)

    def chrome(x, y):
        """Left: pale to violet chrome. Right: flat cyan. It changes along the bend."""
        up = (base(x) - y) / (160 * ky)
        glow = ramp(((140, 92, 255), (64, 128, 255), CYAN, (140, 248, 255), (236, 254, 255)), up)
        return mix(glow, CYAN, smooth((x - left - 430 * kx) / (430 * kx)))

    canvas.paint(edge, "edge", MAGENTA)
    canvas.paint(word, "word", chrome)

    for m, f in heat.items():
        if m in word:
            j, i = divmod(m, canvas.w)
            ends = ((110, 210, 255), BLUE) if m in v_heat else (BLUE, VIOLET, (132, 62, 210))
            tone = ramp((chrome((i + .5) * PX, (j + .5) * PY), *ends), f)  # the V's ends as its stream begins
            canvas.samples[m] = ("word", tone)

    cells = [[cell(canvas, c, r) for c in range(cols)] for r in range(rows)]

    # the V's break dissolves straight up: big and dense at the break, smaller, thinner and dimmer higher up
    sparks = random.Random(7)
    x0, x1, y0 = sources[0]
    top_row, rise = int(y0 // CH), y0 / CH
    for r in range(top_row, 0, -1):  # the top row stays clear of the logo above
        high = (top_row - r) / max(1, rise)  # 0 at the break, 1 at the top of the picture
        first, last = int(x0 // CW) - (high > .3), int(x1 // CW) + (high > .3)
        count = max(1, round((last - first + 1) * (.75 - .55 * high)))
        for c in sparks.sample(range(first, last + 1), min(count, last - first + 1)):
            if not (0 <= c < cols and 0 <= r < rows) or any(samples_of(canvas, c, r)) or cells[r][c][0] != " ":
                continue
            glyphs = ("\u259f\u259e\u259a\u2599\u2584\u2590" if high < .2 else "\u259e\u259a\u258c\u2580" if high < .42
                      else "\u2598\u259d\u2596\u2597" if high < .7 else "\u25aa\u00b7")
            colour = ramp(((110, 210, 255), BLUE, (110, 96, 250), VIOLET, (132, 62, 210)), high)
            cells[r][c] = (sparks.choice(glyphs), mix(colour, BG, high * .45), None)

    # the hills: dots, only in cells that are clear on both sides
    dots = hills(cols, rows)
    clear = {(c, r) for c, r in dots
             if all(cells[r][i][0] == " " and not cells[r][i][2] for i in (c - 1, c, c + 1) if 0 <= i < cols)}
    for c, r in clear:
        cells[r][c] = (*dots[(c, r)], None)

    def empty(c, r):
        return all(cells[r][i][0] == " " for i in (c - 1, c, c + 1))

    # stars, coloured specks and notes, never beside a shape
    free = {(c, r) for r in range(rows) for c in range(1, cols - 1) if empty(c, r)}
    for item in SPECKS[next(name for name, size in SIZES.items() if size == (cols, rows))].split():
        c, r, glyph, colour = item.split(",")
        if (int(c), int(r)) in free:
            cells[int(r)][int(c)] = (glyph, tuple(bytes.fromhex(colour)), None)
    aura(canvas, cells, (sx, sy, sr))
    return cells

# The small logo: two palms on one shared foot, both trunks bent `))`, one filled outline; then `.md`.
# Pixels of a 10x20 cell. A leaf is (bend x, bend y, tip x, tip y, half width) from the left crown's hub.
LOGO_SIZE = (18, 6)
LOGO_FOOT, LOGO_HUBS = (56, 118), ((31, 36), (102, 36))
LOGO_ARMS = ((61, 66), (96, 86))  # each trunk's bend point: both right of the straight line
LOGO_LEAVES = ((-24, -17, -30, 21, 5.5), (-16, -40, -32, -10, 5), (13, -42, 30, -13, 5), (26, -17, 30, 19, 5.5))
MD = ["...............CC", "...............CC", "...CCCCCCCC.CCCCC", "...CC.CC.CC.CC.CC", "...CC.CC.CC.CC.CC",
      "CC.CC.CC.CC.CCCCC"]  # half columns by half rows
MD_AT = (17, 6)


def logo(leaves=LOGO_LEAVES, arms=LOGO_ARMS, hubs=LOGO_HUBS, flat=None):
    """The logo's cells; `flat` draws the outline in that one colour."""
    canvas = Canvas(*LOGO_SIZE)
    foot = LOGO_FOOT
    trunks, rim, crowns = set(), set(), set()
    for side, (hub, bend) in enumerate(zip(hubs, arms)):
        path = bezier([foot, bend, hub], 24)
        arm = canvas.stroke([(x, y, 10 - 5 * n / 24) for n, (x, y) in enumerate(path)])
        trunks |= arm
        low = 40 if side else 58  # the left trunk leans across its own light near the crown: it starts lower
        rim |= {m for m in arm - canvas.shifted(arm, -5, 0) if (m // canvas.w + .5) * PY > low}
        for bx, by, tx, ty, r in leaves:
            turn = -1 if side else 1
            path = bezier([hub, (hub[0] + bx * turn, hub[1] + by), (hub[0] + tx * turn, hub[1] + ty)], 16)
            crowns |= canvas.stroke([(x, y, max(1, r * math.sin(math.pi * (.22 + .78 * n / 16)) ** .7))
                                     for n, (x, y) in enumerate(path)])
    trunks |= canvas.polygon([(foot[0] - 14, 120), (foot[0] - 7, 100), (foot[0] + 7, 100), (foot[0] + 13, 120)])
    top = min(hub[1] for hub in hubs)

    def bark(x, y):
        return ramp(((48, 22, 102), (84, 42, 160), (122, 72, 212)), (120 - y) / (120 - top))

    def lit(x, y):
        up = (112 - y) / (112 - top)
        return mix(bark(x, y), ramp(((150, 80, 210), (232, 90, 168), (255, 168, 90)), up * 1.25 - .15), up * 1.7)

    def leaf(x, y):
        return ramp(((184, 138, 252), (140, 86, 232), (100, 56, 180)), y / 50)

    canvas.paint(trunks, "logo", flat or bark)
    canvas.paint(rim, "logo", flat or lit)
    canvas.paint(crowns, "logo", flat or leaf)
    for j, line in enumerate(MD):
        for i, ink in enumerate(line):
            if ink == "C":
                x, y = (MD_AT[0] + i) * CW / 2, (MD_AT[1] + j) * CH / 2
                canvas.paint(canvas.polygon([(x, y), (x + CW / 2, y), (x + CW / 2, y + CH / 2), (x, y + CH / 2)]),
                             "logo", CYAN)
    def crisp(c, r):
        """A cell without the faint squares around a small shape: a tone close to the night is the night."""
        glyph, fg, bg = cell(canvas, c, r)
        dim = lambda colour: colour and max(abs(x - y) for x, y in zip(colour, BG)) < 44
        bg = None if dim(bg) else bg
        if dim(fg):
            return BLANK if not bg else (glyph, BG, bg)
        return glyph, fg, bg

    return [[crisp(c, r) for c in range(canvas.cols)] for r in range(canvas.rows)]


SUN_GLOW, WORD_GLOW = (255, 50, 150), (90, 60, 220)


def aura(canvas, cells, sun):
    """A dim light behind the sun and the word: only the night around them takes it, so edges stay as they are."""
    sx, sy, sr = sun
    lit = [(c, r) for r in range(canvas.rows) for c in range(canvas.cols)
           if sum(v is not None and v[0] == "word" for v in samples_of(canvas, c, r)) > .5 * ALL]
    for r, row in enumerate(cells):
        for c, (glyph, fg, bg) in enumerate(row):
            if bg:
                continue
            far = math.hypot((c + .5) * CW - sx, (r + .5) * CH - sy) - sr
            sun_light = .17 * math.exp(-(max(0, far) / 30) ** 2) * min(1, (r + .2) / 2.2) if far > 3 else 0
            near = min((math.hypot((c - i) * .5, r - j) for i, j in lit if abs(c - i) < 7 and abs(r - j) < 4), default=9)
            word_light = .1 * math.exp(-(near / 1.7) ** 2)
            colour = mix(mix(BG, WORD_GLOW, word_light), SUN_GLOW, sun_light)
            if max(abs(a - b) for a, b in zip(colour, BG)) > 3:
                row[c] = (glyph, fg, colour)


def runs(row):
    """(text, fg, bg) runs of one row."""
    out = []
    for glyph, fg, bg in row:
        key = [fg if glyph != " " else None, bg]
        if out and out[-1][1:] == key:
            out[-1][0] += glyph
        else:
            out.append([glyph, *key])
    return [tuple(x) for x in out]


SIZES = {"full": (116, 19), "side": (90, 21), "compact": (78, 13)}


def main(compat=False):
    """Writes the cells per size; `compat` adds the s13 names (`full/3`, PALMS, FAVOURITE) for the old printer."""
    lines = ['"""The start picture\'s cells, written by start_art_scene.py: per size, rows of (text, fg, bg) runs."""',
             f"PALM = {PALM!r}", "CELLS = {"]
    for name, (cols, rows) in SIZES.items():
        lines.append(f"    {name!r}: [")
        lines += [f"        {runs(row)!r}," for row in scene(cols, rows)]
        lines.append("    ],")
    dots = hills(*LEFT_BLOCK, LEFT_RIDGES, 1, 1)
    under = [[(*dots[c, r], None) if (c, r) in dots else BLANK for c in range(LEFT_BLOCK[0])] for r in range(LEFT_BLOCK[1])]
    lines += ["    'left': ["] + [f"        {runs(row)!r}," for row in under] + ["    ],"]
    lines += ["    'logo': ["] + [f"        {runs(row)!r}," for row in logo()] + ["    ],", "}"]
    if compat:
        lines += ["PALMS, FAVOURITE = {3: PALM}, 3", "CELLS.update({k + '/3': v for k, v in list(CELLS.items())})"]
    pathlib.Path(__file__).with_name("start_art_cells.py").write_text("\n".join(lines + [""]), encoding="utf-8")


if __name__ == "__main__":
    main("--compat" in sys.argv)
