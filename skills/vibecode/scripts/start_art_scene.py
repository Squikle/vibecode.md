"""The source of the start picture: the scene as curves and shapes, turned into terminal cells.

Usage: python start_art_scene.py   writes start_art_cells.py.
Coordinates are pixels of a 10x20 cell. Solid shapes are sampled 8x16 times a cell; each cell gets the block glyph
and two averaged colours closest to its samples, so an edge takes a mix of both. Thin lines are one glyph a cell.
Back to front: the triangle's echoes, the sun, the triangle, the palms, the underline, the word, the sparks of the
the two letter tops blowing away, the outlined hills, the specks, the glow.
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import math, pathlib, random

BG = (13, 10, 20)
CYAN, MAGENTA = (24, 240, 255), (255, 34, 188)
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
    if not own[0] and len(own[1]) < .25 * ALL:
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


def blocky(got):
    """A cell of a crown: its two commonest tones as they are; a third one joins the nearer of the two."""
    same = {}
    for group in ("sun", "body", "rim"):
        own = [v[1] for v in got if v and v[0] == group]
        if own:
            same[group] = mean(own)
    tones = [BG if not v else same.get(v[0], v[1]) for v in got]
    counts = {}
    for t in tones:
        counts[t] = counts.get(t, 0) + 1
    top = sorted(counts, key=lambda t: -counts[t])[:2]
    return fit([min(top, key=lambda u: sum((a - b) ** 2 for a, b in zip(t, u))) for t in tones])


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
    if any(s and s[0] == "crown" for s in got):
        return blocky(got)
    return fit([s[1] if s else BG for s in got])


# --- the word ---
# Strokes per letter: (x, up, radius) with the baseline at 0, x-height 100.
LETTERS = {
    "V": (132, [[(-44, 212, 9), (12, 100, 14), (60, 6, 12)],
                [(60, 6, 10), (95, 104, 10), (130, 202, 6)]]),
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


# The hills: thin outlines drawn with line glyphs, a range a side; they take only empty cells.
LEFT_BLOCK = (28, 5)
LEFT_RANGE = [r"   /\      ",
              r"  /  \/\   ",
              r" /\  /  \  ",
              r"/  \/  \ \ "]
RIGHT_RANGE = [r"                 /\   ",
               r"                /  \  ",
               r"          /\   / /\ \/",
               r"    /\   /  \_/ /  \ \ ",
               r" /\/  \_/ /\ \ /    \ "]
LINES = {"/": "\u2571", "\\": "\u2572", "_": "\u2581"}


def hills(cols, rows):
    """{(column, row): (glyph, colour)} of both ranges, purple at the foot to blue at the peaks."""
    out = {}
    for lines, left in ((LEFT_RANGE, 0), (RIGHT_RANGE, cols - len(RIGHT_RANGE[0]))):
        for j, line in enumerate(lines):
            high = (len(lines) - 1 - j) / 4
            for i, ch in enumerate(line):
                if ch in LINES:
                    out[left + i, rows - len(lines) + j] = (LINES[ch], ramp((PURPLE, (110, 76, 220), BLUE, (90, 170, 255)), high))
    return out


# The two crowns in quarter cells (5x10 px) from the hub, leaf by leaf, back to front: (layer, thickness, bend, tip).
# Blocky leaves in tiers, uneven on purpose.
NEAR_CROWN = (
    (0, 2, (1, -9), (-9, -7)), (0, 3, (7, -13), (15, -6)), (0, 3, (-11, -12), (-30, -4)),
    (1, 3, (11, -8), (15, 3)), (1, 3, (-19, -6), (-35, 6)),
    (2, 3, (11, -4), (13, 10)), (2, 3, (-12, 0), (-19, 12)),
)
# The far crown is too small for curves, so it is drawn by hand: a quarter cell a character, the character is the tone.
# Its hub and the stencil, one for the wide pictures and one for the compact.
FAR_CROWN = ((15, 4), (
    "......3roo...................",
    "...rr3222oo......3333333.....",
    "..r32..1122o..33332222223....",
    ".r3......1221.1321...12223...",
    ".....rr443322111123444..122..",
    "...rr4433322110011233344..12.",
    "..r3332...2211001..223334..1.",
    ".r332................2334....",
    ".332..................2334...",
    ".32....................233...",
    ".2......................23...",
))
FAR_SMALL = ((11, 3), (
    "....rroo....3333.....",
    "..rr2221o..332223....",
    ".r.....122121..1223..",
    ".....rr443112344..12.",
    "..rr44332100123344.1.",
    ".r333..22.00..2334...",
    ".332............334..",
    ".32..............33..",
))
# Where its two hanging leaves go on over the letters: the row of the stencil this begins at, and the rows.
# A tip ends inside the upper edge of a stroke: at least half of the stroke runs on under it, or it cuts the letter.
FAR_TIPS = (9, (
    ".12....................233...",
    ".22.....................34...",
    ".2...........................",
))
SIDE_TIPS = (9, (
    ".12....................233...",
    ".22....................134...",
    ".22......................34..",
    ".2...........................",
))
SMALL_TIPS = (6, (
    ".12.............334..",
    ".22..............4...",
))
# Its tones: 0 in the crown's shadow to 4 on a lit edge, rose and orange toward the sun.
FAR_LEAF = {"0": (50, 26, 106), "1": (80, 43, 153), "2": (114, 66, 204), "3": (150, 98, 236), "4": (190, 146, 254),
            "r": (206, 112, 186), "o": (250, 160, 108)}
LEAF = ((70, 36, 138), (112, 62, 200), (154, 100, 236), (192, 146, 255))  # three purples and a lit edge
SUNLIT = ((214, 128, 216), (255, 170, 118), (255, 226, 96))  # violet to yellow by way of rose, never a brown


# The stars and notes of the approved picture, kept as data so a change elsewhere moves none of them:
# per size `column,row,glyph,rrggbb`.
SPECKS = {
    'full': (
        "4,0,✦,e766c3 95,0,·,b61b8a 112,0,·,584c81 "
        "113,0,✦,6d5fa0 4,1,˙,b61b8a 7,1,✦,6d5fa0 8,1,▘,b61b8a 18,1,·,584c81 "
        "110,1,·,b61b8a 112,1,♪,9e58f0 6,2,·,a6a5b8 20,2,·,b6519c 23,2,·,b61b8a 99,2,▗,584c81 "
        "111,2,·,7241ae 2,3,⋆,17d9e8 5,3,˙,584c81 25,3,·,15abb8 44,3,▘,584c81 46,3,·,b6519c "
        "36,5,▘,7241ae 112,6,▪,6d5fa0 5,7,✦,17d9e8 34,7,·,7241ae "
        "46,7,·,584c81 55,7,·,7241ae 59,7,✦,e720ab 3,8,·,7241ae 52,8,·,a6a5b8 113,8,·,584c81 1,9,·,7241ae "
        "83,9,✦,6d5fa0 3,10,·,b61b8a 4,10,·,b6519c 7,13,·,584c81 1,14,·,15abb8 34,15,·,b61b8a 73,16,·,15abb8 "
        "77,16,·,7241ae 95,16,⋆,9050da 99,16,·,a6a5b8 43,17,·,15abb8 58,17,·,15abb8 68,17,·,a6a5b8 73,17,▗,7241ae "
        "101,17,·,a6a5b8 23,18,·,584c81 32,18,·,b6519c 44,18,▪,e720ab "),
    'side': (
        "5,0,·,584c81 7,0,·,15abb8 1,1,·,b6519c 3,1,·,a6a5b8 "
        "6,1,·,584c81 86,1,♪,9e58f0 13,2,✦,e766c3 3,3,♪,18f0ff "
        "14,3,˙,7241ae 32,3,▗,7241ae 38,3,·,a6a5b8 74,3,▘,15abb8 24,4,·,7241ae "
        "87,4,·,b61b8a 3,5,·,15abb8 32,5,·,15abb8 35,5,·,a6a5b8 38,5,·,15abb8 85,5,✦,6d5fa0 36,6,˙,b6519c "
        "5,7,·,7241ae 3,8,·,b6519c 41,8,·,7241ae 42,8,·,b6519c 47,8,·,584c81 4,9,·,7241ae 51,14,·,a6a5b8 "
        "51,16,·,584c81 54,16,·,584c81 60,16,·,b6519c 71,16,·,584c81 76,16,▗,15abb8 44,17,·,b61b8a 51,17,˙,b61b8a "
        "59,17,·,7241ae 14,18,·,b6519c 29,18,▗,b61b8a 31,18,▘,584c81 "),
    'compact': (
        "75,0,♪,9e58f0 2,2,♪,18f0ff "
        "13,2,·,7241ae 4,3,·,584c81 28,3,▘,b6519c 30,3,·,584c81 34,3,▗,b61b8a "
        "43,4,·,15abb8 2,7,·,b61b8a 76,8,⋆,6d5fa0 48,11,⋆,9050da 52,11,⋆,9050da 23,12,·,15abb8 25,12,▪,d2d2e8 "
        "42,12,·,7241ae 46,12,·,584c81 73,12,▗,584c81 "),
}

# The two letter tops blowing away, drawn by hand: per size the V's cloud and the d's, as (left column, rows from the top).
V_FADE = ((110, 210, 255), BLUE, (110, 96, 250), VIOLET, (132, 62, 210))
DRIFT = {
    "full": ((0, (" \u00b7       \u00b7",
                  "      \u00b7",
                  "    \u25aa",
                  " \u2598      \u2597",
                  "    \u259a",
                  "      \u259e\u2599")),
             (104, ("           \u00b7",
                    "         \u25aa",
                    "    \u2596 \u2598",
                    "   \u2597 \u259a  \u259d",
                    "     \u2596 \u2580"))),
    "side": ((0, ("",
                  "\u00b7     \u00b7",
                  "    \u00b7",
                  "  \u25aa",
                  "\u2598     \u2597",
                  "    \u259e",
                  "  \u2596  \u2580")),
             (83, ("    \u00b7",
                   "  \u2598   \u00b7",
                   " \u2597  \u25aa",
                   "  \u259e",
                   "   \u2596"))),
    "compact": ((0, ("\u00b7    \u00b7",
                     "   \u00b7",
                     "  \u2598",
                     "     \u259e",
                     "      \u2599")),
                (71, ("     \u00b7",
                      "  \u00b7 \u25aa",
                      "    \u2598",
                      "  \u2599 \u2597"))),
}


# The trunks' colours: dark to lit, then the sunny rim.
PALM = {"dark": (46, 22, 98), "mid": (92, 48, 170), "lit": (150, 94, 236), "rim": (255, 144, 78), "sun": (255, 196, 110),
        "rose": (232, 88, 172)}
FAR = .2  # how far the farther palm fades to the night
SHADOW = (7.5, 5)  # the drop shadow: one step down and to the right, the same under every letter and the line
V_SIZE, V_SHIFT, V_BOLD = 1.08, 22, 1.18  # the V against the other letters: size, nearer the i, bolder
V_WIDE = {116: (1.07, 1.1, -4)}  # per picture width: the V's extra size, width and shift
V_CUT, CHIP = 180, 2.2  # where the V's left arm breaks off, and how steeply the break slants
D_CUT, D_CHIP = 172, 1.6  # the same for the last d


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
    for ch, x0, t in placed:
        for number, stroke in enumerate(LETTERS[ch][1]):
            pts = []
            if ch == "d" and t > .8 and number == 1:
                stroke = [(86, 204, 9), (78, 104, 12), (70, 4, 12)]  # the last d stands taller, to burn
            if ch == "V":  # bigger round its foot, and nearer the i
                grow, wide, shift = V_WIDE.get(cols, (1, 1, 0))
                stroke = [(60 + (px - 60) * V_SIZE * grow * wide + V_SHIFT + shift, 6 + (up - 6) * V_SIZE * grow,
                           r * V_BOLD) for px, up, r in stroke]
            for n, (px, up, r) in enumerate(stroke):
                end = n in (0, len(stroke) - 1)
                r = r * (1 - .22 * smooth(t) if end else 1.0)  # the right half is the sharper brush
                pts.append((*place(x0, t, px, up), max(2.6, r * k * weight)))
            shape = canvas.stroke(pts)
            word |= shape
            if (ch, number) == ("V", 0) or (ch == "d" and t > .8 and number == 1):
                top = V_CUT * V_WIDE.get(cols, (1,))[0] if ch == "V" else D_CUT
                burning.append((shape, t, top, ch == "V"))
        if ch == ".":
            dot_x = place(x0, t, 13, 12)[0]

    # two letter tops burn away: a ragged piece is cut off, and the letter goes lighter and bluer under the cut
    heat, lip = {}, set()
    for shape, t, top, v in burning:
        jitter, gone = {}, set()
        edge = random.Random(8 if v else 1221)
        glow = 44 if v else 34
        points = {}
        for n in shape:
            j, i = divmod(n, canvas.w)
            x, y = (i + .5) * PX, (j + .5) * PY
            points[n] = (i, j, x, (base(x) - y) / (ky * (1.08 - .14 * smooth(t * 1.4))))
        high = [x for _, _, x, up in points.values() if up > top - 50]
        cx = sum(high) / len(high)
        for n, (i, j, x, up) in points.items():
            slant = CHIP * (cx - x) / kx if v else D_CHIP * (cx - x)  # both break off diagonally, lower on their outer side
            cell_ = (i // 4, j // 8)  # a quarter cell a chip
            over = up - top + slant + jitter.setdefault(cell_, edge.uniform(-26, 18) if v else edge.uniform(-20, 12))
            if over > 0:
                gone.add(n)
            elif over > -glow and (v or up > top - 55):
                heat[n] = 1 + over / glow
        word -= gone
        if not v:
            lip = canvas.grown({n for n, (_, _, _, up) in points.items() if up > top - 45}, 12 * k)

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
    faded = {name: mix(rgb, BG, FAR * (.6 if name in ("rim", "sun") else 1)) for name, rgb in PALM.items()}

    def trunk(shape, tone, sunny_right, foot_y, top_y, whole=None, edge=12, shade=0, halo=7):
        """Dark purple at the foot, violet above, a ring every second row; the sunny edge turns rose, then orange by the crown."""
        span = {}
        for m in shape:
            j, i = divmod(m, canvas.w)
            lo, hi = span.get(j, (i, i))
            span[j] = (min(lo, i), max(hi, i))

        def height(y):
            return (foot_y - y) / (foot_y - top_y)

        def shaded(y):
            """The crown's shadow on the top of the trunk."""
            return .8 * max(0, min(1, 1.6 - (y - top_y) / shade)) if shade else 0

        def body(x, y):
            lo, hi = span[int(y / PY)]
            across = (x / PX - .5 - lo) / max(1, hi - lo)
            colour = ramp((tone["dark"], tone["mid"], tone["lit"]), (across if sunny_right else 1 - across) * .65 + .4 * height(y))
            colour = mix(colour, BG, .3) if int(y / CH) % 2 else colour
            return mix(colour, tone["dark"], shaded(y))

        def rim(x, y):
            colour = ramp((tone["mid"], tone["mid"], tone["lit"], tone["rose"], tone["rim"], tone["rim"], tone["sun"]), height(y))
            return mix(colour, tone["dark"], .4 * shaded(y))

        canvas.clear(canvas.grown(shape, halo * k) - (whole or shape) if halo else set())  # the dark edge never cuts the trunk itself
        canvas.paint(shape, "body", body)
        canvas.paint(shape - canvas.shifted(shape, (-edge if sunny_right else edge) * k, 0), "rim", rim)

    def curved(foot, ctrl, top, width):
        path = bezier([foot, ctrl, top], 24)
        return canvas.stroke([(x, y, (width - width * .38 * n / 24) * k) for n, (x, y) in enumerate(path)])

    def stamp(pixels, dark):
        """Writes quarter cells into the picture; over the sun a leaf is one dark silhouette."""
        for (cu, cv), tone in pixels.items():
            if not (0 <= cu < cols * 2 and 0 <= cv < rows * 2):
                continue
            for j in range(cv * SY // 2, (cv + 1) * SY // 2):
                for i in range(cu * SX // 2, (cu + 1) * SX // 2):
                    at = j * canvas.w + i
                    over_sun = canvas.samples[at] and canvas.samples[at][0] == "sun"
                    canvas.samples[at] = ("crown", dark if over_sun else tone)
            canvas.chars.pop((cu // 2, cv // 2), None)

    def drawn(art, hub, tips=None):
        """Stamps a crown drawn by hand, or its tips; before the sun, its stripes and gaps alike, it is one dark shape."""
        (left, top), stencil = art
        first, stencil = tips or (0, stencil)
        left, top = round(hub[0] / (CW / 2)) - left, round(hub[1] / (CH / 2)) - top + first
        pixels = {(left + u, top + v): key for v, line in enumerate(stencil) for u, key in enumerate(line) if key != "."}
        stamp({(cu, cv): LEAF[0] if math.hypot((cu + .5) * CW / 2 - sx, (cv + .5) * CH / 2 - sy) < sr else FAR_LEAF[key]
               for (cu, cv), key in pixels.items()}, LEAF[0])

    def crown(leaves, hub, tones, light):
        """Stamps the leaves as quarter cells: a lit upper edge, a notched lower one, its shadow on what lies under."""
        hu, hv = round(hub[0] / (CW / 2)), round(hub[1] / (CH / 2))
        pixels = {}
        for layer, thick, bend, tip in leaves:
            base_tone, high = tones[layer], tones[layer + 1]
            path = bezier([(0, 0), (bend[0] * kx, bend[1] * min(1, ky)), (tip[0] * kx, tip[1] * min(1, ky))], 160)
            columns = {}
            for n, (u, v) in enumerate(path):
                t = max(1, round((thick - (cols < 90) * .6) * math.sin(math.pi * (.3 + .66 * n / 160))))
                cu, cv = hu + math.floor(u + .5), hv + math.floor(v + .5)
                lo, hi = columns.get(cu, (cv, cv + t - 1))
                columns[cu] = (min(lo, cv), max(hi, cv + t - 1))
            for cu, (top, low) in columns.items():
                for cv in range(top, low + 1):
                    pixels[cu, cv] = high if cv == top else base_tone
                if abs(cu - hu) > 3:  # a gap of night keeps the leaf apart from those behind it
                    pixels.pop((cu, low + 1), None)
                    pixels.pop((cu, top - 1), None)
                if layer < 2 and light and (cu - hu) * (sx - hub[0]) >= -40:  # the sun's side of the crown
                    near = 1 - (math.hypot(cu * CW / 2 - sx, top * CH / 2 - sy) - sr * 1.2) / (sr * 1.1)
                    if near > 0:
                        pixels[cu, top] = ramp((high,) + light, near)
        for du in (-1, 0):
            for dv in (0, 1):
                pixels[hu + du, hv + dv] = tones[0]
        stamp(arched({at_: tone for at_, tone in pixels.items() if at_[1] >= 0}), tones[0])

    def arched(pixels):
        """Where the frame cuts a leaf flat, its ends step down half a cell, so the top reads as an arch."""
        tops = {}
        for cu, cv in pixels:
            tops[cu] = min(cv, tops.get(cu, cv))
        runs = [[]]
        for cu in sorted(tops):
            if runs[-1] and (cu != runs[-1][-1] + 1 or tops[cu] != tops[runs[-1][-1]]):
                runs.append([])
            runs[-1].append(cu)
        for run in runs:
            end = (len(run) - 6) // 2
            if len(run) > 8 and tops[run[0]] <= 1:
                for cu in run[:end] + run[-end:]:
                    pixels[cu, tops[cu] + 1] = pixels.pop((cu, tops[cu]))
        return pixels

    near_crown = (dot_x - 92 * kx, 72 * ky)
    far_crown = (dot_x + 184 * kx, 96 * ky)
    near = curved((dot_x + 24 * kx, H + 6), (dot_x + 84 * kx, 172 * ky), near_crown, 15.5)
    # the right palm: out of the left one's foot in one straight line, a layer the word and the line only cover, never cut
    root = (dot_x + 42 * kx, H + 6)
    far = curved(root, ((root[0] + far_crown[0]) / 2, (root[1] + far_crown[1]) / 2), far_crown, 12.5)
    trunk(far, faded, False, H, far_crown[1], edge=6, shade=26 * ky, halo=0)
    drawn(FAR_CROWN if cols >= 90 else FAR_SMALL, far_crown)
    layer = {m: canvas.samples[m] for m in far - near if canvas.samples[m][0] in ("body", "rim")}
    trunk(near, PALM, True, H, near_crown[1], near | far)
    crown(NEAR_CROWN, near_crown, LEAF, SUNLIT)

    # the underline: one brush stroke, thin at its left end, over its shadow. Its top follows the curve in eighth steps;
    # its foot takes the nearest place where a cell holds only line over shadow, so the pink edge never breaks.
    curve = bezier(at((34, 357), (270, 328), (730, 299), (1112, 297)), 48)
    under, shade, last = set(), set(), rows * CH
    for c in range(cols):
        x = (c + .5) * CW
        seg = next(((a, b) for a, b in zip(curve, curve[1:]) if a[0] <= x <= b[0]), None)
        if not seg:
            continue
        (x0, y0), (x1, y1) = seg
        along = (x - curve[0][0]) / (curve[-1][0] - curve[0][0])
        thick = max(5, 18.5 * min(1, k + .1) * math.sin(math.pi * min(.93, along * .9 + .05)) ** .7)
        top = round((y0 + (y1 - y0) * (x - x0) / (x1 - x0) + 2 - thick / 2) / 2.5) * 2.5
        top = min(top, (rows - 1) * CH - 2.5)  # the pink needs a row under the line
        edge_ = (top // CH + 1) * CH
        top = max(top, edge_ - thick - 7.5) if along < .2 else top  # no tall stub at the thin tip
        foot = min((edge_ + part for part in (0, 7.5, 10, 12.5, 15)), key=lambda v: abs(v - top - thick))
        foot = last = min(foot, last)  # the foot only climbs, or one column stands out as a notch
        for mask, high, low in ((under, top, foot), (shade, foot, edge_ + (CH if foot > edge_ else CH / 2))):
            mask |= canvas.polygon([(c * CW, high), ((c + 1) * CW, high), ((c + 1) * CW, low), (c * CW, low)])
    canvas.clear(canvas.grown(under | shade, 6 * k) - under - shade - set(layer))
    canvas.paint(under, "word", lambda x, y: mix((160, 236, 255), CYAN, x / (500 * kx)))
    canvas.paint(shade, "edge", MAGENTA)

    # from the letters' foot down both trunks stand in front of the underline, the far one darker;
    # the near one's dark edge is the shadow that parts them. The word, drawn next, covers both.
    def footed(mask):
        return {m for m in mask if (m // canvas.w + .5) * PY > base((m % canvas.w + .5) * PX) - 10 * ky}

    back = footed(far - canvas.grown(near, 7 * k))
    trunk(back, {name: mix(rgb, BG, .34 * (.6 if name in ("rim", "sun") else 1)) for name, rgb in PALM.items()},
          False, H, far_crown[1], far | near)
    trunk(footed(near), PALM, True, H, near_crown[1], near | (set(layer) - footed(layer)) | back)
    canvas.clear(footed(canvas.grown(near, 24 * k) & canvas.grown(back, 24 * k)) - near - back)  # no chip of line between them

    edge = set()
    if cols >= 90:  # the small word has no shadow: pink closes the gaps in its letters
        edge = canvas.shifted(word, *SHADOW) - word
        edge = (edge - lip) | (canvas.shifted(word, SHADOW[0], 0) - word) & lip  # no pink lid on the d
    both = word | edge
    canvas.clear(canvas.grown(both, 6.5 * k) - both - set(layer))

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
            tone = ramp((chrome((i + .5) * PX, (j + .5) * PY), (110, 210, 255), BLUE), f)  # as the cloud begins
            canvas.samples[m] = ("word", tone)

    # the tips of the far crown's two hanging leaves lie over the letters
    drawn(FAR_CROWN if cols >= 90 else FAR_SMALL, far_crown, FAR_TIPS if cols > 90 else SIDE_TIPS if cols == 90 else SMALL_TIPS)

    cells = [[cell(canvas, c, r) for c in range(cols)] for r in range(rows)]

    for (c, r), dot in hills(cols, rows).items():
        if cells[r][c] == BLANK:
            cells[r][c] = (*dot, None)

    def empty(c, r):
        return all(cells[r][i][0] == " " for i in (c - 1, c, c + 1))

    # stars, coloured specks and notes, never beside a shape
    free = {(c, r) for r in range(rows) for c in range(1, cols - 1) if empty(c, r)}
    size = next(name for name, fits in SIZES.items() if fits == (cols, rows))
    for item in SPECKS[size].split():
        c, r, glyph, colour = item.split(",")
        if (int(c), int(r)) in free:
            cells[int(r)][int(c)] = (glyph, tuple(bytes.fromhex(colour)), None)
    for left, picture in DRIFT[size]:
        for r, line in enumerate(picture):
            high = 1 - r / (len(picture) - 1)
            for c, glyph in enumerate(line, left):
                if glyph != " " and c < cols and cells[r][c] == BLANK:
                    cells[r][c] = (glyph, mix(ramp(V_FADE, high), BG, high * .4), None)
    aura(cells, (sx, sy, sr))
    return cells

# The small logo: two palms on one shared foot, both trunks bent `))`; then `.md`. Set by hand, a glyph a cell: at this size
# a curve turned into cells leaves half-dark squares at its edges. Per row: the glyphs, the tone of each, the tone under it.
# The shade stands only in cells that are full of leaf or trunk, never on the night beside them.
LOGO = (("▗▅▖▗▅▄ ▄▆▖▗▅▖     ", "476584.587574", "............."),
        ("▗▆▆▃▂▄ ▗▇▃▄▆▄     ", "356335.462165", "..276....783."),
        ("▘  ▜▙▝ ▘ ▟▍ ▝▎    ", "3..23325.3o.32", ".............."),
        ("    ▜▋  ▗▌      █ ", "....35..46", ".....q...r"),
        ("    ▐▍▍▟▌▘█▜▛█▐▛█ ", "....23v35v", ".....6..v."),
        ("    ▐▌▌▛▗▖█▐▌█▐▙█ ", "....1343", ".....34."))
LOGO_VIOLET = ((40, 22, 86), (72, 40, 142), (106, 62, 192), (140, 94, 230), (164, 122, 238), (186, 154, 240))  # tones 0 to 9
LOGO_LIT = {"o": (244, 154, 126), "r": (226, 118, 162), "q": (200, 100, 178), "v": (160, 90, 212)}  # a trunk's sunny edge
LOGO_MD = ((106, 178, 255), (126, 162, 255), (146, 146, 255))  # `.md` from the dot to the `d`
LOGO_WARM = (240, 136, 176), {12: .1, 13: .25, 14: .08, 15: .19, 16: .42}  # the same sun on the letters, by column
LOGO_SHADE = (70, 70, 190), {4: .06, 5: .14}  # and their shade, by row


def logo():
    """The logo's cells."""
    def tone(key):
        return None if key == "." else LOGO_LIT.get(key) or ramp(LOGO_VIOLET, int(key) / 9)

    def letter(c, r):
        warm = mix(ramp(LOGO_MD, (c - 8) / 8), LOGO_WARM[0], LOGO_WARM[1].get(c, 0) * (6 - r) / 3)
        return mix(warm, LOGO_SHADE[0], LOGO_SHADE[1].get(r, 0))

    return [[BLANK if glyph == " " else (glyph, tone(ink[c]), tone(under[c])) if c < len(ink) else (glyph, letter(c, r), None)
             for c, glyph in enumerate(line)] for r, (line, ink, under) in enumerate(LOGO)]


SUN_GLOW = (255, 50, 150)


def aura(cells, sun):
    """A dim light behind the sun: only the night around it takes it, so edges stay as they are."""
    sx, sy, sr = sun
    for r, row in enumerate(cells):
        for c, (glyph, fg, bg) in enumerate(row):
            if bg:
                continue
            far = math.hypot((c + .5) * CW - sx, (r + .5) * CH - sy) - sr
            sun_light = .17 * math.exp(-(max(0, far) / 30) ** 2) * min(1, (r + .2) / 2.2) if far > 3 else 0
            colour = mix(BG, SUN_GLOW, sun_light)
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
             "import sys", "if sys.version_info < (3, 10):",
             '    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)',
             "    sys.exit(2)",
             f"PALM = {PALM!r}", "CELLS = {"]
    for name, (cols, rows) in SIZES.items():
        lines.append(f"    {name!r}: [")
        lines += [f"        {runs(row)!r}," for row in scene(cols, rows)]
        lines.append("    ],")
    under = [[BLANK] * LEFT_BLOCK[0]] * LEFT_BLOCK[1]  # no hills under the left text
    lines += ["    'left': ["] + [f"        {runs(row)!r}," for row in under] + ["    ],"]
    lines += ["    'logo': ["] + [f"        {runs(row)!r}," for row in logo()] + ["    ],", "}"]
    if compat:
        lines += ["PALMS, FAVOURITE = {3: PALM}, 3", "CELLS.update({k + '/3': v for k, v in list(CELLS.items())})"]
    pathlib.Path(__file__).with_name("start_art_cells.py").write_text("\n".join(lines + [""]), encoding="utf-8")


if __name__ == "__main__":
    main("--compat" in sys.argv)
