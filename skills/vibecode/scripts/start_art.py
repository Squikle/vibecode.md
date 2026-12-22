"""The start screen of `vibecode`: the picture (start_art_cells.py), a few true facts and the pick of a CLI.

Usage: python start_art.py [--style a|b] [--size full|compact|line]
  a  wide: the small logo and the facts on top, the picture, the menu.   b  left text: the facts beside the picture.
`show()` draws the screen at the interactive start only; VIBECODE_ART=0 turns it off. Run directly it is a preview:
the menu takes keys at a terminal and starts nothing.
"""
import concurrent.futures, importlib.util, json, os, pathlib, shutil, subprocess, sys

HERE = pathlib.Path(__file__).resolve().parent
CYAN, MAGENTA, PINK, PURPLE = (24, 240, 255), (255, 34, 188), (255, 112, 214), (150, 72, 204)
VIOLET, GREY, WHITE, DARK = (176, 120, 255), (138, 132, 166), (236, 240, 255), (13, 10, 20)
ORANGE = (255, 150, 72)
COLOUR = {"opencode": CYAN, "claude": ORANGE, "pi": VIOLET}
BLANK = (" ", None, None)
STYLE = "a"
BLOCK = 28  # columns of the text beside the picture in style b

# The small logo: a V of two palms whose trunks meet at the foot, then `.md`.
LOGO = (" ▄▀▀▄▄▀▀▄  ▄▀▀▄▄▀▀▄",
        "▐▘▗▞▜▛▚▖▝▌▐▘▗▞▜▛▚▖▝▌",
        "    ▜▙          ▟▛  ▗▖",
        "     ▝▙▖      ▗▟▘▛▜▜▖▄▟▌",
        "       ▜█▄▄▄▄█▛ ▪▌▐▐▌▙▟▌")


def load(name: str):
    """A module beside this file, by its path (isolated mode, `-I`, puts no folder on sys.path)."""
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def branch_of(folder) -> str:
    try:
        r = subprocess.run(["git", "-C", str(folder), "rev-parse", "--abbrev-ref", "HEAD"],
                           capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return ""
    return r.stdout.strip() if r.returncode == 0 else ""


def clean(text: str) -> str:
    return "".join(c for c in text if c.isprintable())


def facts(folder=None, engine: str = None) -> list:
    """(label, value) pairs, all true: the kit's version, the project, its branch, the seat's CLI."""
    folder = pathlib.Path(folder or os.getcwd()).resolve()
    version = HERE.parent / "VERSION"
    out = [("version", version.read_text(encoding="utf-8").strip() if version.is_file() else "unknown"),
           ("project", clean(folder.name) or "/")]
    branch = branch_of(folder)
    out += [("branch", clean(branch))] if branch else []
    try:
        seat = json.loads((folder / ".work/seat.json").read_text(encoding="utf-8"))
        out.append(("seat", clean(f"{seat['env']} since {seat['since'][:10]}")))
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return out + ([("engine", engine)] if engine else [])


def cells_of(size: str) -> list:
    """The picture as rows of (char, fg, bg)."""
    return [[(ch, fg, bg) for text, fg, bg in row for ch in text] for row in load("start_art_cells").CELLS[size]]


def text(string: str, fg=None, bg=None) -> list:
    return [(ch, fg, bg) for ch in string]


def pad(row: list, width: int) -> list:
    return row[:width] + [BLANK] * (width - len(row))


def small_logo() -> list:
    """The palm V in magenta and violet, `.md` in cyan."""
    rows = []
    for r, line in enumerate(LOGO):
        row = []
        for c, ch in enumerate(line):
            if (r >= 3 and c >= 16) or (r == 2 and c >= 20):
                colour = CYAN
            else:
                colour = (PINK if r < 2 else MAGENTA) if c < 11 else (VIOLET if r < 2 else PURPLE)
            row.append((ch, colour if ch != " " else None, None))
        rows.append(row)
    return rows


def labelled(info: list, width: int) -> list:
    return [text(f"{label:<9}", GREY) + text(value[:width - 9], WHITE) for label, value in info]


def header(info: list, cols: int) -> list:
    """Five rows: the small logo at the left, the facts beside it."""
    lines = [text("Vibecode", CYAN) + text(".md", MAGENTA)] + labelled(info, max(20, cols - 32))
    lines = (lines + [[]] * 6)[:max(5, len(lines))]
    return [pad(logo, 32) + line for logo, line in zip(small_logo(), lines[:5])]


def boot_text(info: list, have: dict) -> list:
    """Style b's left block: the logo, then what the machine really has."""
    rows = small_logo()
    rows = [row[:BLOCK] for row in rows] + [[]]
    rows += [text("vibecode.md BIOS", CYAN), []] + labelled(info, BLOCK - 1) + [[]]
    for env, version in have.items():
        head = f"Detecting {env} ".ljust(21, ".") + " "
        rows.append(text(head, GREY) + text("ok" if version else "no", COLOUR[env] if version else MAGENTA))
    return rows


def menu(have: dict, install: dict, chosen: str, cols: int, live: bool) -> list:
    """The boxed pick: the launcher's CLIs in its order, the chosen row a bright bar."""
    values = {env: have[env] or "missing: " + install[env] for env in have}
    inner = min(cols - 2, max(48, max(len(v) for v in values.values()) + 20))
    edge = lambda left, label, right: text(left + "═", PURPLE) + text(label, PINK) + text(
        "═" * max(0, inner - 1 - len(label)) + right, PURPLE)
    rows = [edge("╔", " SELECT YOUR CLI ", "╗")]
    for number, env in enumerate(have, 1):
        on = env == chosen
        bar = COLOUR[env] if on else None
        line = text(f" {'►' if on else ' '} {number}  ", DARK if on else GREY, bar)
        line += text(f"{env:<11}", DARK if on else COLOUR[env], bar)
        line += text(values[env][:inner - 18].ljust(inner - 17), DARK if on else GREY, bar)
        rows.append(text("║", PURPLE) + line[:inner] + text("║", PURPLE))
    keys = " ↑↓ or 1-3 · Enter start · Esc quit " if live else f" default: {chosen} "
    return rows + [edge("╚", keys, "╝")]


def layout(style: str, cols: int, lines: int, size: str = "") -> tuple:
    """(style, picture size) that fits, the menu always staying on screen; "" is no picture."""
    if size:
        return "a", size if size != "line" else ""
    if style == "b" and cols >= BLOCK + 90 and lines >= 25:
        return "b", "side"
    if cols >= 116 and lines >= 29:
        return "a", "full"
    return "a", "compact" if cols >= 78 and lines >= 23 else ""


def body(style: str, size: str, info: list, have: dict, cols: int) -> list:
    """Every row above the menu."""
    if style == "b":
        left = boot_text(info, have)
        return [pad(left[r] if r < len(left) else [], BLOCK) + row for r, row in enumerate(cells_of(size))]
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


def enable_ansi(stream) -> bool:
    """Windows consoles read escapes only after ENABLE_VIRTUAL_TERMINAL_PROCESSING."""
    if os.name != "nt" or not stream.isatty():
        return True
    import ctypes, msvcrt
    kernel = ctypes.windll.kernel32
    handle = ctypes.c_void_p(msvcrt.get_osfhandle(stream.fileno()))
    mode = ctypes.c_uint32()
    return bool(kernel.GetConsoleMode(handle, ctypes.byref(mode)) and kernel.SetConsoleMode(handle, mode.value | 4))


def write(stream, rows: list, env) -> None:
    plain = bool(env.get("NO_COLOR"))
    out = "".join(paint(row, has_truecolor(env), plain) + "\n" for row in rows)
    try:
        out.encode(stream.encoding or "ascii")
        fits = plain or enable_ansi(stream)
    except (UnicodeError, LookupError):
        fits = False
    stream.write(out if fits else "Vibecode.md\n")
    stream.flush()


def pressed() -> str:
    """One key of a terminal: up, down, enter, esc or the character."""
    if os.name == "nt":
        import msvcrt
        key = msvcrt.getwch()
        if key in ("\x00", "\xe0"):
            return {"H": "up", "P": "down"}.get(msvcrt.getwch(), "")
    else:
        import termios, tty
        fd = sys.stdin.fileno()
        saved = termios.tcgetattr(fd)
        try:
            tty.setcbreak(fd)
            key = os.read(fd, 8).decode("utf-8", "replace")
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, saved)
        if key in ("\x1b[A", "\x1bOA"):
            return "up"
        if key in ("\x1b[B", "\x1bOB"):
            return "down"
    return {"\r": "enter", "\n": "enter", "\x1b": "esc", "\x03": "esc"}.get(key, key)


def choose(envs: list, chosen: str, read, redraw) -> str | None:
    """Arrows move, a number picks at once, Enter takes the chosen, Esc is None."""
    while True:
        try:
            key = read()
        except (KeyboardInterrupt, EOFError):
            return None
        if key == "esc":
            return None
        if key == "enter":
            return chosen
        if key.isdigit() and 1 <= int(key) <= len(envs):
            redraw(envs[int(key) - 1])
            return envs[int(key) - 1]
        if key in ("up", "down"):
            chosen = envs[(envs.index(chosen) + (1 if key == "down" else -1)) % len(envs)]
            redraw(chosen)


def wanted(stream, env) -> bool:
    """Only a person at a terminal sees it."""
    if env.get("VIBECODE_ART", "").lower() in ("0", "off", "no") or env.get("NO_COLOR") or env.get("CI"):
        return False
    return env.get("TERM") != "dumb" and stream.isatty() and sys.stdin.isatty()


def show(folder=None, engine: str = None, stream=None, env=None) -> None:
    """The start's call: draws the logo and picture when `wanted`; no failure here may stop the start."""
    try:
        stream, env = stream or sys.stdout, os.environ if env is None else env
        if wanted(stream, env):
            cols, lines = shutil.get_terminal_size()
            style, size = layout(STYLE, cols, lines)
            write(stream, body(style, size, facts(folder, engine), {}, cols), env)
    except Exception:  # decoration only
        pass


def preview(style: str, size: str, folder: pathlib.Path, stream, env) -> None:
    """The whole screen with the launcher's own CLI list and default; a pick starts nothing."""
    cli = load("vibecode_cli")
    with concurrent.futures.ThreadPoolExecutor() as pool:
        have = dict(zip(cli.ENVS, pool.map(cli.version_of, cli.ENVS)))
    default = cli.default_env(folder, have)
    cols, lines = shutil.get_terminal_size()
    style, size = layout(style, cols, lines, size)
    plain = bool(env.get("NO_COLOR"))
    live = not plain and env.get("TERM") != "dumb" and stream.isatty() and sys.stdin.isatty()
    width = BLOCK + 90 if style == "b" else 116 if size == "full" else 78 if size == "compact" else cols
    indent = [BLANK] * max(0, (min(width, cols) - min(cols - 2, 50) - 2) // 2)

    def boxed(chosen):
        return [indent + row for row in menu(have, cli.INSTALL, chosen, cols - len(indent), live)]

    top = header(facts(folder), cols) if plain else body(style, size, facts(folder), have, cols)
    write(stream, top + boxed(default), env)
    if not live:
        return

    def redraw(chosen):
        stream.write(f"\x1b[{len(boxed(chosen))}A")
        write(stream, boxed(chosen), env)

    picked = choose(list(cli.ENVS), default, pressed, redraw)
    if picked is None:
        stream.write("nothing started\n")
    elif not have[picked]:
        stream.write(f"{picked} is missing (`{picked} --version` does not run); get it: {cli.INSTALL[picked]}\n")
    else:
        stream.write(f"preview only: vibecode would now start {picked}\n")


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
