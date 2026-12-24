"""Moved to machine/command/, the file of the same name: this one runs it in its own place, for all that still imports or
starts it here (`deploy.py`, core/deploy/move.py, an installed copy). The four files that did are the same text."""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)


def _moved(here):
    import pathlib, re, shutil
    tops = [*pathlib.Path(here).resolve().parents]
    if at := shutil.which("vibecode"):  # an installed copy that the older updater renewed has no machine/ yet: the clone's
        at = pathlib.Path(at).resolve()
        text = at.read_bytes()[:2000].decode("utf-8", "replace")
        tops += [at.parents[1], *(pathlib.Path(p) for p in re.findall(r'"([^"\n]+)[\\/]bin[\\/]vibecode', text) if "$" not in p)]
    name = pathlib.Path(here).name
    return next((p for top in tops if (p := top / "machine/command" / name).is_file()), None) or sys.exit(
        f"{name} is in machine/command/ of the vibecode clone, and there is none here: start `vibecode` once, it renews this copy")


__file__ = str(_moved(__file__))
with open(__file__, encoding="utf-8") as _file:
    _text = _file.read()
exec(compile(_text, __file__, "exec"), globals())
