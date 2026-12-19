import subprocess
import pytest
from mem import gitsync as gs
from mem.config import git


def add(root, author="a", content="data"):
    name = f"inbox/20260101T120000Z-{author}-1234567890abcdef.md"
    gs.authorize(root, name, content)
    (root / "inbox").mkdir(exist_ok=True)
    (root / name).write_text(content)
    return name


def clone(v, remote):
    gs.sync(True)
    other = v.parent / "second"
    git(v.parent, "clone", str(remote), str(other))
    return other


def test_offline(setup):
    v, remote, _ = setup
    with pytest.raises(ValueError):
        gs.sync()
    assert gs.sync(True) == "Synced"
    down = remote.rename(remote.with_name("offline"))
    name = add(v)
    assert gs.sync() == gs.LOCAL
    assert not git(v, "status", "--porcelain").stdout
    down.rename(remote)
    assert gs.sync() == "Synced"
    assert git(remote, "show", f"main:{name}").stdout == "data"


@pytest.mark.parametrize("state", ["staged", "tracked", "untracked", "committed", "unknown"])
def test_block(setup, state):
    v, remote, _ = setup
    gs.sync(True)
    before = git(remote, "rev-parse", "main").stdout
    name = {"untracked": "notes", "unknown": "inbox/bad.md"}.get(state, "profile.md")
    (v / name).write_text("change")
    if state in ("staged", "committed"):
        git(v, "add", name)
    if state == "committed":
        git(v, "commit", "-qm", "manual")
    with pytest.raises(ValueError):
        gs.sync()
    assert git(remote, "rev-parse", "main").stdout == before


def test_race(setup, monkeypatch):
    v, remote, _ = setup
    other = clone(v, remote)
    a, b = add(v), add(other, "b")
    net = gs.network
    calls = []
    def race(root, *args):
        if root == v and args[0] == "push":
            if not calls:
                gs.sync_locked(other)
            calls.append(1)
        return net(root, *args)
    monkeypatch.setattr(gs, "network", race)
    assert gs.sync() == "Synced"
    assert len(calls) == 2
    assert all((v / name).exists() for name in (a, b))


def test_conflict(setup):
    v, remote, _ = setup
    other = clone(v, remote)
    add(v)
    add(other, content="different")
    gs.sync_locked(other)
    with pytest.raises(ValueError, match="Rebase conflict"):
        gs.sync()
    with pytest.raises(ValueError, match="Finish the merge"):
        gs.sync()


def test_limit(setup, monkeypatch):
    v, _, _ = setup
    gs.sync(True)
    add(v)
    calls = []
    net = gs.network
    def busy(root, *args):
        if args[0] == "push":
            calls.append(1)
            return subprocess.CompletedProcess(args, 1, "", "non-fast-forward")
        return net(root, *args)
    monkeypatch.setattr(gs, "network", busy)
    with pytest.raises(ValueError, match="three retries"):
        gs.sync()
    assert len(calls) == 4


def test_lock(setup):
    import fcntl
    v, _, _ = setup
    with gs.locked(v), (v / ".git/mem.lock").open("a") as second:
        with pytest.raises(BlockingIOError):
            fcntl.flock(second, fcntl.LOCK_EX | fcntl.LOCK_NB)
    with gs.locked(v):
        assert (v / ".git/mem.lock").is_file()


def test_tamper(setup):
    v, remote, _ = setup
    gs.sync(True)
    name = add(v)
    (v / name).write_text("replacement")
    with pytest.raises(ValueError):
        gs.sync()
    assert not git(remote, "ls-tree", "main", "inbox").stdout


def test_two_clones_receive(setup):
    v, remote, _ = setup
    other = clone(v, remote)
    name = add(v)
    gs.sync()
    assert gs.sync_locked(other) == "Synced"
    assert (other/name).read_text() == "data"
