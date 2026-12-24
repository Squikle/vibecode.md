"""A `gh` that is no `gh`: `put(folder)` makes the program, first on the path of a test. It answers from `gh.json` beside it, notes each
call in `gh.log`, and knows no server. A program and no batch file, as the kit refuses those."""
import io
import json
import os
import sys
import zipfile
from pathlib import Path

SCRIPT = '''import json, os, sys
here, name, args = {here!r}, {name!r}, sys.argv[1:]
with open(os.path.join(here, "gh.log"), "a", encoding="utf-8") as log:
    log.write(json.dumps([name, *args]) + "\\n")
path = os.path.join(here, "gh.json")
world = json.load(open(path, encoding="utf-8"))
if world.get("down"):
    sys.exit(world["down"])
def save():
    json.dump(world, open(path, "w", encoding="utf-8"))
if args[:2] == ["pr", "list"]:
    print(json.dumps([p for p in world["pulls"] if p["state"] == "OPEN"]))
elif args[:2] == ["pr", "view"]:
    print(json.dumps(next(p for p in world["pulls"] if str(p["number"]) == args[2])))
elif args[:2] == ["pr", "close"]:
    pull = next(p for p in world["pulls"] if str(p["number"]) == args[2])
    for text in [x.partition("=")[2] for x in args if x.startswith("--comment=")]:
        pull["comments"].append({{"viewerDidAuthor": True, "body": text}})
        save()
    if world.pop("cut", None):
        save()
        sys.exit("cut off after the comment")
    pull["state"] = "CLOSED"
    save()
else:
    sys.exit("the made gh does not know " + " ".join(args))
'''


def put(folder, name="gh"):
    script = SCRIPT.format(here=str(folder), name=name)
    if sys.platform != "win32":
        path = folder / name
        path.write_text(f"#!{sys.executable}\n{script}", encoding="utf-8")
        path.chmod(0o755)
        return path
    import ensurepip  # its pip has the small program that starts a script on Windows
    wheel = next((Path(ensurepip.__file__).parent / "_bundled").glob("pip-*.whl"))
    with zipfile.ZipFile(wheel) as pip:
        starter = pip.read(f"pip/_vendor/distlib/{'t64-arm' if 'ARM64' in os.environ.get('PROCESSOR_ARCHITECTURE', '') else 't64'}.exe")
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w") as one:
        one.writestr("__main__.py", script)
    path = folder / f"{name}.exe"
    path.write_bytes(starter + f'#!"{sys.executable}"\n'.encode() + packed.getvalue())
    return path


def calls(folder):
    log = folder / "gh.log"
    return [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
