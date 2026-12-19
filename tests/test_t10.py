import os
from pathlib import Path
import shutil
import sys
import subprocess
import zipfile

import pytest
import t10_inspect as audit
from mem.config import git

ROOT = Path(__file__).resolve().parents[1]


def test_inventory_not_contents(tmp_path, monkeypatch):
    archive = tmp_path / "private sample.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("../../outside.md", "supersecret")
        z.writestr("folder/conversations-000.json", "[]")
        z.writestr("memories.json", "[]")
        z.writestr("private.png", "fake")
    monkeypatch.setattr(zipfile.ZipFile, "open", lambda *a: pytest.fail("read a payload"))
    path = audit.dragged_path(str(archive).replace(" ", "\\ "))
    before = list(tmp_path.iterdir())
    result = audit.inspect(path)
    assert "source=ZIP files=4" in result and "CONVERSATIONS count=1" in result
    assert "MEMORIES count=1" in result
    assert "private" not in result and "supersecret" not in result
    assert list(tmp_path.iterdir()) == before


def test_inspect_big_file(tmp_path):
    path = tmp_path / "conversations.json"
    with path.open("wb") as f:
        f.write(b'\xef\xbb\xbf  [')
        f.truncate(150 * 1024 * 1024)
    result = audit.inspect(path)
    assert "prefix=ARRAY" in result and "MiB=150.0" in result
    (tmp_path/"link").symlink_to(path)
    assert "files=1" in audit.inspect(tmp_path)
    with pytest.raises(ValueError):
        audit.inspect(tmp_path / "link")


def test_inspector_standalone(tmp_path):
    source = tmp_path / "private.txt"
    source.write_text("private secret")
    proc = subprocess.run([sys.executable, "-I", "-S", ROOT / "scripts/t10_inspect.py"],
                          input=str(source)+"\n", capture_output=True, text=True)
    assert proc.returncode == 0 and "TEXT count=1" in proc.stdout
    assert "private" not in proc.stdout + proc.stderr


@pytest.mark.parametrize("mode", ["decline", "wrong_owner", "public", "exists", "install"])
def test_mac_setup(tmp_path, mode):
    # Never use real GitHub. Replace the exact origin with a temporary bare remote.
    if mode == "install" and not os.environ.get("MEM_TEST_CODEX"):
        pytest.skip("requires bwrap and standalone CLI")
    repo = tmp_path / "hub.git"
    seed = tmp_path / "seed"
    git(tmp_path, "init", "-b", "main", str(seed))
    for name in ("INDEX", "profile"):
        (seed / (name+".md")).write_text("# "+name+"\n")
    git(seed, "add", "INDEX.md", "profile.md")
    git(seed, "commit", "-qm", "Seed")
    git(tmp_path, "clone", "--bare", str(seed), str(repo))
    start = git(repo, "rev-parse", "main").stdout
    tools = tmp_path / "bin"
    tools.mkdir()
    (tools/"uname").write_text('#!/bin/bash\nif [[ "$1" == -m ]]; then echo arm64; else echo Darwin; fi\n')
    (tools/"gh").write_text('''#!/bin/bash
if [[ "$1" == --version || "$1" == auth ]]; then exit 0; fi
if [[ "$1 $2" == 'api user' ]]; then
    if [[ "$MODE" == wrong_owner ]]; then echo no; else echo example; fi
elif [[ "$1 $2" == 'api repos/example/agent-memory' ]]; then
    if [[ "$MODE" == public ]]; then echo invalid; else echo example/agent-memory; fi
else exit 88; fi
''')
    for f in tools.iterdir():
        f.chmod(0o700)
    (tools/"uv").symlink_to(shutil.which("uv"))
    if mode == "install":
        (tools/"codex").symlink_to(Path(os.environ["MEM_TEST_CODEX"]).resolve(strict=True))
    stage = tmp_path / "pack"
    scripts = stage/"scripts"
    scripts.mkdir(parents=True)
    for name in ("pyproject.toml", "uv.lock", "README.md", "LICENSE"):
        shutil.copy(ROOT/name, stage/name)
    shutil.copytree(ROOT/"src", stage/"src")
    launcher = scripts/"Mem-Mac.command"
    launcher.write_text((ROOT/"scripts/Mem-Mac.command").read_text().replace("/opt/homebrew/bin:/usr/local/bin:", ""))
    (scripts/"t10_setup.sh").write_text((ROOT/"scripts/t10_setup.sh").read_text().replace("https://github.com/$account/agent-memory.git", str(repo)))
    base = tmp_path/"MemPersonal"
    if mode == "exists":
        base.mkdir()
    env = dict(os.environ, MODE=mode, UV_PYTHON=sys.executable, UV_OFFLINE="1", PATH=str(tools)+":/usr/bin:/bin", TMPDIR=str(tmp_path))
    proc = subprocess.run([os.getenv("MEM_TEST_BASH", "bash"), launcher, "--t10-setup"], input="n\n" if mode=="decline" else "y\n",
                          env=env, capture_output=True, text=True, timeout=75)
    if mode == "install":
        assert proc.returncode == 0 and "T10-SETUP READY" in proc.stdout, (proc.stdout,proc.stderr)
        assert (base/"bin/mem").is_file()
        assert (base/"pilot/.mem.toml").read_text().strip() == 'project = "personal"'
        assert not git(base/"agent-memory", "status", "--porcelain").stdout
    else:
        assert proc.returncode and not (base/"venv").exists()
    assert git(repo, "rev-parse", "main").stdout == start
