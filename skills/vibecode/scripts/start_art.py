"""The start screen of `vibecode`: the picture (start_art_cells.py), a few true facts, the project and CLI menus.

Usage: python start_art.py [--style a|b] [--size full|compact|line]
  a  wide: the small logo and the facts on top, the picture, the menu.   b  left text: the facts beside the picture.
`vibecode` draws it at an interactive start (`opening`; VIBECODE_ART=0 turns it off) and asks its plain questions
when nothing is drawn. The menus take their rows as data. Run directly this file is a preview: the other projects
are made-up rows, and a pick starts nothing.
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import concurrent.futures, importlib.util, json, os, pathlib, re, shutil, time, unicodedata

HERE = pathlib.Path(__file__).resolve().parent
CYAN, MAGENTA, PINK, PURPLE = (24, 240, 255), (255, 34, 188), (255, 112, 214), (150, 72, 204)
VIOLET, GREY, WHITE, DARK = (176, 120, 255), (138, 132, 166), (236, 240, 255), (13, 10, 20)
ORANGE = (255, 150, 72)
LOGO_BLUE = (126, 162, 255)  # the letters of the small logo
COLOUR = {"opencode": CYAN, "claude": ORANGE, "pi": VIOLET}
BLANK = (" ", None, None)
NAMES = {"opencode": "OpenCode", "claude": "Claude", "pi": "pi"}
STYLE = "a"
BLOCK = 28  # columns of the text beside the picture in style b
KIT = 16  # columns of `◆ new vibecode`: the sign a chat in OpenCode has there (core/view/mark/sign.tsx), then the word
SHOWN = 6  # the most project rows on screen; the list scrolls
MENU_COLS, MENU_LINES = 60, 11  # a smaller window gets the plain questions


def load(name: str):
    """A module beside this file, by its path (isolated mode, `-I`, puts no folder on sys.path)."""
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


known = load("projects")
branch_of = known.branch_of  # read from .git's files: a git that hangs would hold the start


def clean(text: str) -> str:
    return "".join(c for c in text if c.isprintable())


def facts(folder=None) -> list:
    """(label, value) pairs, all true: the kit's version, the project, its branch, the seat's CLI (not on the new core,
    where a seat file is a left-over)."""
    folder = pathlib.Path(folder or os.getcwd()).resolve()
    version = HERE.parent / "VERSION"
    out = [("version", version.read_text(encoding="utf-8").strip() if version.is_file() else "unknown"),
           ("project", clean(folder.name) or "/")]
    out.append(("branch", clean(branch_of(folder)) or "-"))
    try:
        seat = {} if known.core_root(folder) else json.loads((folder / ".work/seat.json").read_text(encoding="utf-8"))
        out.append(("seat", clean(f"{seat['env']} since {seat['since'][:10]}")))
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return out


def cells_of(size: str) -> list:
    """The picture as rows of (char, fg, bg)."""
    return [[(ch, fg, bg) for text, fg, bg in row for ch in text] for row in load("start_art_cells").CELLS[size]]


def text(string: str, fg=None, bg=None) -> list:
    return [(ch, fg, bg) for ch in string]


def pad(row: list, width: int) -> list:
    return row[:width] + [BLANK] * (width - len(row))


def small_logo() -> list:
    """The two palms that make the `V`, and `.md`."""
    return cells_of("logo")


def labelled(info: list, width: int) -> list:
    return [text(f"{label:<9}", GREY) + text(value[:width - 9], WHITE) for label, value in info]


def header(info: list, cols: int) -> list:
    """Six rows: the small logo at the left, the facts beside it. Under 52 columns plain rows cut to the window."""
    title = text("Vibecode", LOGO_BLUE) + text(".md", MAGENTA)
    if cols < 52:
        return [row[:cols] for row in [title] + (labelled(info, cols) if cols >= 20 else [])]
    lines = [title] + labelled(info, cols - 32)
    lines = (lines + [[]] * 6)[:6]
    return [pad(logo, 32) + line for logo, line in zip(small_logo(), lines)]


def boot_text(info: list, have: dict) -> list:
    """Style b's left block: the logo, then what the machine really has."""
    values = dict(info)
    rows = [row[:BLOCK] for row in small_logo()] + [[]]
    rows.append(text("vibecode.md BIOS ", WHITE) + text("v" + values.pop("version"), PINK))
    rows += [text(f"{label.title():<9}", GREY) + text(value[:BLOCK - 10], WHITE) for label, value in values.items()]
    rows.append([])
    for env, version in have.items():
        number = re.search(r"\d+(\.\w+)+", version or "")
        found = number.group() if number else "ok" if version else "missing"
        rows.append(text("Detecting ", GREY) + text(f"{NAMES.get(env, env):<9}", WHITE)
                    + text(found[:BLOCK - 20], COLOUR[env] if version else MAGENTA))
    return rows


def frame(title: str, lines: list, keys: str, inner: int, height: int) -> list:
    """The retro box, `height` rows inside, so one step can replace the other in place."""
    def edge(left, label, right):
        label = clean(label)[:inner - 1]
        return text(left + "═", PURPLE) + text(label, PINK) + text("═" * (inner - 1 - len(label)) + right, PURPLE)

    body = [text("║", PURPLE) + pad(lines[i] if i < len(lines) else [], inner) + text("║", PURPLE)
            for i in range(height)]
    return [edge("╔", title, "╗")] + body + [edge("╚", keys, "╝")]


def entry(on: bool, number: int, parts: list, bar: tuple, inner: int) -> list:
    """One choice; `parts` are (text, colour), the chosen one a bright bar."""
    back = bar if on else None
    line = text(f" {'►' if on else ' '} {number}  ", DARK if on else GREY, back)
    for string, colour in parts:
        line += text(string, DARK if on else colour, back)
    return (line + text(" " * inner, None, back))[:inner]


def column(value: str, width: int) -> str:
    return value[:width - 1].ljust(width)


def names_of(rows: list) -> list:
    """The rows' names; two that are alike get their parent folder's in front."""
    names = [r["name"] for r in rows]
    return [clean(f"{os.path.basename(os.path.dirname(r['path']))}/{r['name']}" if names.count(r["name"]) > 1
                  else r["name"]) for r in rows]


def name_width(rows: list) -> int:
    return min(28, max(14, max(map(len, names_of(rows))) + 1))


def project_menu(projects: list, chosen: int, inner: int, shown: int, height: int, keys: str = "") -> list:
    """Step 1. `projects`: projects.py's rows; `chosen` -1: none is."""
    known = load("projects")
    first = max(0, min(chosen - shown + 1, len(projects) - shown))
    room = inner - 6 - KIT - 10 - 10  # for name and branch: the number, the CLI and the last use have theirs
    names, wide = names_of(projects), min(name_width(projects), max(14, room))
    room -= wide
    lines = []
    for index in range(first, min(first + shown, len(projects))):
        row = projects[index]
        note, name = known.note(row), (column(names[index], wide), WHITE)
        if row["base"] is False:
            parts = [(note, MAGENTA)]
        elif note:
            parts = [name, (note, MAGENTA)]
        else:
            new = row["kit"] == known.NEW
            parts = [name, ("◆ " if new else "  ", MAGENTA), (column(row["kit"], KIT - 2), GREY),
                     (column(clean(row["branch"] or "-"), min(16, room)) if room > 5 else "", GREY),
                     (column(clean(row["env"] or "-"), 10), COLOUR.get(row["env"], GREY)), (known.ago(row["used"]), GREY)]
        bar = MAGENTA if note else COLOUR.get(row["env"], CYAN)
        lines.append(entry(index == chosen, index + 1, parts, bar, inner))
    more = ("  ▲" if first else "") + ("  ▼" if first + shown < len(projects) else "")
    keys = keys or f" ↑↓ or number · Enter next · Esc quit{more} "
    return frame(" SELECT YOUR PROJECT ", lines, keys, inner, height)


def cli_menu(have: dict, install: dict, chosen: str, project: str, inner: int, height: int, keys: str = "") -> list:
    """Step 2: the launcher's CLIs in its order. `have`: name to version, None when missing."""
    lines = [entry(env == chosen, number, [(f"{env:<11}", COLOUR[env]),
                                           (have[env] or "missing: " + install[env], GREY)], COLOUR[env], inner)
             for number, env in enumerate(have, 1)]
    keys = keys or " ↑↓ or 1-3 · Enter start · Esc quit "
    return frame(f" SELECT YOUR CLI · {clean(project)} ", lines, keys, inner, height)


def sample_rows(folder: pathlib.Path, has_base: bool) -> list:
    """The preview's projects: this folder as it is, then two made-up ones."""
    now = time.time()
    try:
        seat = folder / ".work/seat.json"
        env, used = clean(json.loads(seat.read_text(encoding="utf-8"))["env"]), seat.stat().st_mtime
    except (OSError, ValueError, KeyError, TypeError):
        env, used = "", None
    here = {"name": clean(folder.name) or "/", "path": str(folder), "branch": clean(branch_of(folder)), "env": env,
            "kit": known.NEW if known.core_root(folder) else known.OLD,
            "used": used, "here": True, "base": has_base, "reachable": True}
    made = [{"name": name, "path": f"/projects/{name}", "branch": branch, "env": env, "used": now - age, "here": False,
             "kit": kit, "base": True, "reachable": True}
            for name, kit, branch, env, age in (("my-app", known.NEW, "main", "opencode", 7200),
                                                ("web-shop", known.OLD, "feat/cart", "pi", 3 * 86400))]
    return [here] + made if has_base else made + [here]


def layout(style: str, cols: int, lines: int, size: str = "") -> tuple:
    """(style, picture size) that fits, the menu always staying on screen; "" is no picture."""
    if size:
        return "a", size if size != "line" else ""
    if style == "b" and cols >= BLOCK + 90 and lines >= 27:
        return "b", "side"
    if cols >= 116 and lines >= 30:
        return "a", "full"
    return "a", "compact" if cols >= 78 and lines >= 24 else ""


def body(style: str, size: str, info: list, have: dict, cols: int) -> list:
    """Every row above the menu."""
    if style == "b":
        picture, hills = cells_of(size), cells_of("left")
        left = (boot_text(info, have) + [[]] * len(picture))[:len(picture)]
        for r, row in enumerate(hills, len(picture) - len(hills)):
            left[r] = left[r] or row
        return [pad(text_row, BLOCK) + row for text_row, row in zip(left, picture)]
    return header(info, cols) + (cells_of(size) if size else [])


def sgr(colour: tuple, layer: int, truecolor: bool) -> str:
    if truecolor:
        return f"{layer};2;{colour[0]};{colour[1]};{colour[2]}"
    r, g, b = (0 if c < 48 else 1 if c < 115 else (c - 35) // 40 for c in colour)
    return f"{layer};5;{16 + 36 * r + 6 * g + b}"


def paint(row: list, truecolor: bool, plain: bool = False) -> str:
    """One row as ANSI text (`plain`: no escapes), its trailing blanks dropped."""
    while row and row[-1][0] == " " and not row[-1][2]:
        row = row[:-1]
    if plain:
        return "".join(ch for ch, _, _ in row)
    out, now = [], (None, None)
    for ch, fg, bg in row:
        want = (fg if ch != " " else now[0], bg)
        if want != now:
            codes = ["0"] + ([sgr(want[0], 38, truecolor)] if want[0] else [])
            codes += [sgr(bg, 48, truecolor)] if bg else []
            out.append(f"\x1b[{';'.join(codes)}m")
            now = want
        out.append(ch)
    return "".join(out) + ("\x1b[0m" if now != (None, None) else "")


def has_truecolor(env) -> bool:
    if env.get("COLORTERM", "").lower() in ("truecolor", "24bit") or env.get("WT_SESSION"):
        return True
    if env.get("TERM_PROGRAM") in ("iTerm.app", "vscode", "WezTerm", "ghostty"):
        return True
    return os.name == "nt" or any(x in env.get("TERM", "") for x in ("direct", "kitty"))


def enable_ansi(stream):
    """A Windows console reads escapes only in one mode: turns it on and returns what puts the console's own back.
    None: it takes none."""
    if os.name != "nt" or not stream.isatty():
        return lambda: None
    import ctypes, msvcrt
    kernel = ctypes.windll.kernel32
    handle = ctypes.c_void_p(msvcrt.get_osfhandle(stream.fileno()))
    mode = ctypes.c_uint32()
    if not (kernel.GetConsoleMode(handle, ctypes.byref(mode)) and kernel.SetConsoleMode(handle, mode.value | 4)):
        return None
    return lambda: kernel.SetConsoleMode(handle, mode.value)


def real_console() -> bool:
    """Keys can be read: Windows' NUL says it is a terminal and is none."""
    if os.name != "nt":
        return True
    import ctypes, msvcrt
    handle = ctypes.c_void_p(msvcrt.get_osfhandle(sys.stdin.fileno()))
    return bool(ctypes.windll.kernel32.GetConsoleMode(handle, ctypes.byref(ctypes.c_uint32())))


def write(stream, rows: list, env, end: str = "\n", before: str = "") -> bool:
    """`rows` as one write, after the cursor moves `before`; False, and nothing written: this stream cannot show it."""
    plain = bool(env.get("NO_COLOR"))
    out = before + "\n".join(paint(row, has_truecolor(env), plain) for row in rows) + end
    try:
        out.encode(stream.encoding or "ascii")
    except (UnicodeError, LookupError):
        return False
    restore = (lambda: None) if plain else enable_ansi(stream)
    if restore is None:
        return False
    try:
        stream.write(out)
        stream.flush()
    except BaseException:  # a write cut short leaves its colour on
        print("" if plain else "\x1b[0m", end="", file=stream, flush=True)
        raise
    finally:
        restore()
    return True


def pressed() -> str:
    """One key of a terminal: up, down, enter, esc or the character. Ctrl+C raises, as at any question."""
    if os.name == "nt":
        import msvcrt
        key = msvcrt.getwch()
        if key in ("\x00", "\xe0"):
            return {"H": "up", "P": "down"}.get(msvcrt.getwch(), "")
        if key == "\x03":
            raise KeyboardInterrupt
    else:
        import termios, tty
        fd = sys.stdin.fileno()
        saved = termios.tcgetattr(fd)
        try:
            tty.setcbreak(fd)
            key = os.read(fd, 8).decode("utf-8", "replace")
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, saved)
        if not key:
            raise EOFError
        if key in ("\x1b[A", "\x1bOA"):
            return "up"
        if key in ("\x1b[B", "\x1bOB"):
            return "down"
    return {"\r": "enter", "\n": "enter", "\x1b": "esc"}.get(key, key)


def drop_typed() -> None:
    """Throws away the keys typed so far: none may answer a menu that was not on screen yet."""
    if os.name == "nt":
        import msvcrt
        while msvcrt.kbhit():
            msvcrt.getwch()
    else:
        import termios
        termios.tcflush(sys.stdin.fileno(), termios.TCIFLUSH)


def choose(count: int, at: int, read, redraw, pickable=lambda index: True) -> int | None:
    """Arrows and a number move (two digits past 9), only Enter takes the chosen; `at` -1: none is chosen yet. Esc, q or
    the end of the input is None."""
    digits = ""
    while True:
        try:
            key = read()
        except EOFError:
            return None
        if key in ("esc", "q", "Q"):
            return None
        if key == "enter":
            if at >= 0 and pickable(at):
                return at
        elif key.isascii() and key.isdecimal():
            digits = digits + key if 1 <= int(digits + key) <= count else key
            if 1 <= int(digits) <= count:
                at = int(digits) - 1
                redraw(at)
            continue
        elif key in ("up", "down"):
            step = 1 if key == "down" else -1
            at = (at + step) % count if at >= 0 else (0 if step > 0 else count - 1)
            redraw(at)
        digits = ""


def narrow(*values) -> bool:
    """No character takes two columns: with one, a row would wrap and a menu could not redraw in place."""
    return not any(unicodedata.east_asian_width(c) in "WF" for value in values for c in value)


class Menus:
    """The two menus under the drawn picture `top`. A pick is the answer, None is the owner leaving; a fault raises."""

    broken = False  # after a fault every later question is the plain one

    def __init__(self, stream, env, cols: int, lines: int, style: str, size: str, top: list):
        self.stream, self.env, self.cols, self.lines = stream, env, cols, lines
        self.style, self.size, self.top = style, size, top

    def put(self, rows: list, before: str = "", end: str = "") -> None:
        if not write(self.stream, rows, self.env, end, before):
            raise OSError("the terminal does not take the menu")

    def indented(self, box: list) -> list:
        """The box under the middle of the picture."""
        width = BLOCK + 90 if self.style == "b" else {"full": 116, "compact": 78}.get(self.size, self.cols)
        indent = [BLANK] * max(0, (min(width, self.cols) - len(box[0])) // 2)
        return [indent + row for row in box]

    def project_box(self, rows: list, at: int, keys: str = "") -> list:
        shown = max(1, min(SHOWN, len(rows), self.lines - len(self.top) - 2))
        inner = min(self.cols - 2, max(58, name_width(rows) + 58))
        return self.indented(project_menu(rows, at, inner, shown, max(shown, 3), keys))

    def cli_box(self, have: dict, install: dict, at: int, name: str, keys: str = "") -> list:
        values = [have[e] or "missing: " + install[e] for e in have]
        inner = min(self.cols - 2, max(58, max(map(len, values)) + 20))
        return self.indented(cli_menu(have, install, list(have)[at], name, inner, len(have), keys))

    def ask(self, count: int, at: int, box, pickable=lambda index: True) -> tuple:
        """Draws `box(at)` and redraws it in place as the keys move: (the pick, the box's rows on screen)."""
        rows = box(at)
        drop_typed()
        self.put(rows)  # no newline after the last row: a window of exactly this height keeps its top row
        up = f"\x1b[{len(rows) - 1}A\r"
        try:
            picked = choose(count, at, pressed, lambda index: self.put(box(index), up), pickable)
        except BaseException:
            self.stream.write("\n")
            raise
        return picked, len(rows)

    def project(self, rows: list) -> int | None:
        """The index of the picked row; the box is taken away again."""
        if not narrow(*(str(r[key]) for r in rows for key in ("name", "branch", "env"))):
            raise ValueError("a two-column character in a row")
        default = 0 if rows[0]["base"] and rows[0]["reachable"] else -1
        picked, high = self.ask(len(rows), default, lambda at: self.project_box(rows, at),
                                lambda index: rows[index]["reachable"])
        self.put([], f"\x1b[{high - 1}A\r\x1b[J")
        return picked

    def now_in(self, folder) -> None:
        """The facts over the picture become the picked folder's; the cursor is right under the picture."""
        try:
            if narrow(pathlib.Path(folder).name, branch_of(folder)):
                top = body(self.style, self.size, facts(folder), {}, self.cols)
                self.put(top, f"\x1b[{len(self.top)}A\r\x1b[J", "\n")
                self.top = top
        except Exception:  # decoration only
            pass

    def cli(self, have: dict, install: dict, default: str, name: str) -> str | None:
        envs = list(have)
        picked, _ = self.ask(len(envs), envs.index(default), lambda at: self.cli_box(have, install, at, name))
        self.stream.write("\n")
        return None if picked is None else envs[picked]


def wanted(stream, env) -> bool:
    """Only a person at a terminal sees it."""
    if env.get("VIBECODE_ART", "").lower() in ("0", "off", "no") or env.get("NO_COLOR") or env.get("CI"):
        return False
    return env.get("TERM") != "dumb" and stream.isatty() and sys.stdin.isatty()


def show(folder=None, stream=None, env=None) -> list:
    """Draws the logo and picture when `wanted`: the rows drawn, [] for none. No failure here may stop the start."""
    try:
        stream, env = stream or sys.stdout, os.environ if env is None else env
        if wanted(stream, env):
            cols, lines = shutil.get_terminal_size()
            top = body(*layout(STYLE, cols, lines), facts(folder), {}, cols)
            if write(stream, top, env):
                return top
    except Exception:  # decoration only
        pass
    return []


def opening(folder, stream=None, env=None):
    """The start's picture, drawn, and its menus; None: nothing is drawn, the plain questions are asked."""
    try:
        stream, env = stream or sys.stdout, os.environ if env is None else env
        cols, lines = shutil.get_terminal_size()
        if not wanted(stream, env) or cols < MENU_COLS or lines < MENU_LINES or not real_console():
            return None
        if not narrow(pathlib.Path(folder).name, branch_of(folder)):
            return None
        top = show(folder, stream, env)
        return Menus(stream, env, cols, lines, *layout(STYLE, cols, lines), top) if top else None
    except Exception:  # the picture never stands in the way
        return None


def preview(style: str, size: str, folder: pathlib.Path, stream, env) -> None:
    """The whole screen with the launcher's own CLI list and default; a pick starts nothing."""
    cli = load("vibecode_cli")
    with concurrent.futures.ThreadPoolExecutor() as pool:
        have = dict(zip(cli.ENVS, pool.map(cli.version_of, cli.ENVS)))
    default = cli.default_env(folder, have)
    projects = sample_rows(folder, cli.deployed(folder))
    cols, lines = shutil.get_terminal_size()
    style, size = layout(style, cols, lines, size)
    plain = bool(env.get("NO_COLOR"))
    live = not plain and env.get("TERM") != "dumb" and stream.isatty() and sys.stdin.isatty() and real_console()
    top = header(facts(folder), cols) if plain else body(style, size, facts(folder), have, cols)
    menus = Menus(stream, env, cols, lines, style, size, top)

    if not live:
        write(stream, top + menus.project_box(projects, 0, f" default: {projects[0]['name']} "), env)
        return
    if not write(stream, top, env):
        return
    at = menus.project(projects)
    chosen = None
    if at is not None:
        row = projects[at]
        chosen = menus.cli(have, cli.INSTALL, row["env"] if have.get(row["env"]) else default, row["name"])
    if chosen is None:
        stream.write("nothing started\n")
    elif not have[chosen]:
        stream.write(f"{chosen} is missing (`{chosen} --version` does not run); get it: {cli.INSTALL[chosen]}\n")
    else:
        stream.write(f"preview only: vibecode would now start {chosen} in {clean(row['name'])}\n")


if __name__ == "__main__":
    args = sys.argv[1:]
    asked = dict(zip(args[::2], args[1::2]))
    bad = len(args) % 2 or set(asked) - {"--size", "--style"}
    if bad or asked.get("--size", "full") not in ("full", "compact", "line") or asked.get("--style", "a") not in ("a", "b"):
        print(__doc__.strip(), file=sys.stderr)
        sys.exit(2)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="strict", encoding="utf-8")
    preview(asked.get("--style", STYLE), asked.get("--size", ""), pathlib.Path.cwd(), sys.stdout, os.environ)
