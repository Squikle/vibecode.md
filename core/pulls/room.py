"""Where the commits of strangers lie: a repository of the kit's own, `.work/kit/pulls.git`. The project never has them, so no git command typed
there can bring one in, by its number neither. It has no files checked out and no hooks, and reads our commits out of the project."""
import os

import common
from branch import server, shared

ANEW = "tell the owner: the folder `.work/kit/pulls.git` is only a copy; once they delete it, the next kit pulls makes it anew"


def _at():
    return common.work() / "kit" / "pulls.git"


def _ref(n):
    return f"refs/pulls/{n}"


def git(*args, **ways):
    """From the main checkout all the same: an address like `../server` counts from there. So would a hooks path: whole, it names a folder that is not there."""
    return shared.git(f"--git-dir={_at()}", "-c", f"core.hooksPath={_at() / 'no-hooks'}", *args, **ways)


def told(*args):
    done = git(*args)
    return done.stdout if done.returncode == 0 else common.refuse(f"git {args[0]} on what strangers sent: {server_said(done)}", ANEW)


def server_said(done):
    from pulls.server import plain  # that file reads this one
    return plain(shared.said(done), 200)


def has(n, head):
    return _at().is_dir() and git("rev-parse", "-q", "--verify", f"{_ref(n)}^{{commit}}").stdout.strip() == head


def _ready():
    """`config` is written last: a run cut off before that begins again. It takes in the project's settings, for the owner's login and address stand there."""
    at, ours = _at(), (common.main_checkout() / shared.told("rev-parse", "--git-common-dir").strip()).resolve()
    if "[include]" not in (common.read(at / "config") or ""):
        shared.told("init", "-q", "--bare", "--template=", f"--object-format={shared.told('rev-parse', '--show-object-format').strip()}", at)
        common.write(at / "objects" / "info" / "alternates", _way(ours / "objects", at / "objects") + "\n")
        common.write(at / "config", f'{common.read(at / "config")}[include]\n\tpath = "{_way(ours / "config", at)}"\n[core]\n\tbare = true\n')
    if (ours / "shallow").is_file():  # where our own history is cut off
        common.write(at / "shallow", common.read(ours / "shallow"))
    else:
        (at / "shallow").unlink(missing_ok=True)


def _way(to, start):
    """Relative, so that the project's folder can be moved; to another drive there is no such way."""
    try:
        return os.path.relpath(to, start.resolve()).replace("\\", "/")
    except ValueError:
        return to.as_posix()


def bring(n, env):
    """From the server into the room. The answer: what went wrong, or nothing."""
    _ready()
    done = git("fetch", "-q", "--no-tags", "--no-prune", "--no-recurse-submodules", "--no-write-fetch-head", "--refmap=", "origin",
               f"+refs/pull/{n}/head:{_ref(n)}", wait=server.FETCH_S, env=env)
    return server_said(done) if done.returncode else ""


def hand_over(n, head):
    """Into the project, for the job that begins now: the only way one of these commits gets there. `kit start` puts its lane on it."""
    done = shared.git("fetch", "-q", "--no-tags", "--no-prune", "--no-recurse-submodules", "--no-write-fetch-head", _at(), _ref(n), wait=server.FETCH_S)
    if done.returncode or shared.sha(head) != head:
        common.refuse(f"the commits of #{n} did not come over: {server_said(done)}", "the same line again; no job was made")


def forget(n):
    if _at().is_dir():
        git("update-ref", "-d", _ref(n))
