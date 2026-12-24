"""The gate of a job on vibecode itself (`kit own`). Its parts stand here and run from the copy on `main`, never from the job's:
a job that changes the gate or a guard is judged by the ones before it. `.kit/ci.json` says nothing here, that is the project's."""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
KIT = "tools/kit"
# `kit.py` in a job's folder hands each command over to `main`'s, which would hold the job's agent files against the old roles
ITSELF = "import sys; sys.path.insert(0, sys.argv.pop(1)); import kit; kit.main_copy = lambda: None; sys.exit(kit.main(sys.argv[1:]))"


def config() -> dict:
    """What `gate_core.load` reads for the project from `.kit/ci.json`. No `paths`: that part runs for each change. The kit's own tests
    run on a copy of its folder and see nothing else: for a change beside it they would say what they said before the release."""
    call = f'"{sys.executable}" -I -X utf8 "{HERE / "own.py"}"'
    return {"docs_only": [], "parts": [{"name": name, "cmd": f"{call} {name}", "timeout": minutes, **({"paths": [f"{KIT}/*"]} if name == "selftest" else {})}
                                       for name, minutes in (("guards", 5), ("roles", 5), ("selftest", 120))]}


def main(argv: list[str]) -> int:
    """One part, in the folder that holds the commit."""
    sys.path.insert(0, str(HERE.parent))
    import common
    from deploy import deploy
    tree = Path.cwd()
    if argv != ["guards"]:  # both by the job's own code, which this folder holds
        return subprocess.call([sys.executable, "-I", "-X", "utf8", "-c", ITSELF, str(tree / KIT), *{"roles": ["roles", "check"]}.get(argv[0], argv)])
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as box:  # as it will lie: the kit finds its place by that
        top = Path(box).resolve() / "project" / common.HIDDEN
        shutil.copytree(tree, top, ignore=shutil.ignore_patterns(".git", "__pycache__"))
        for at in top.parent, top:
            common.git("init", "-q", "-b", "main", cwd=at)
        try:
            kit = top / KIT
            deploy.load(top, {path.relative_to(kit).as_posix(): path.read_text(encoding="utf-8") for path in kit.rglob("*") if path.is_file()})
        except common.Refused as e:
            print(e)
            return 1
    print("each guard loads")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
