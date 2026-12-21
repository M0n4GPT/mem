"""Exercise the installed CLI with a pipe that stays open and never sends input."""
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import subprocess
import sys

import pytest

from mem import context, gitsync
from mem.config import git
from mem.ingest import ingest
from test_vault import RAW

MEM = Path(sys.executable).with_name("mem")


def call(*args, code=0):
    reader, writer = os.pipe()
    try:
        result = subprocess.run([MEM, *args], stdin=reader, capture_output=True,
                                text=True, timeout=10, start_new_session=True)
    finally:
        os.close(reader)
        os.close(writer)
    assert result.returncode == code, result
    if code:
        assert not result.stdout and result.stderr and "Traceback" not in result.stderr
        return result.stderr
    assert not result.stderr
    return result.stdout


def handoff(project, author):
    now = datetime.now(timezone.utc)
    path = project / ".mem/outbox/handoff.md"
    text = RAW.replace("codex", author).replace("2026-01-01T10:30:00", now.isoformat())
    path.write_text(text.replace("2026-01-08", (now + timedelta(days=1)).isoformat()))
    return path


def test_pipe_roundtrip(setup, monkeypatch):
    # CI runners may force ANSI formatting even when stderr is a pipe.
    monkeypatch.setenv("FORCE_COLOR", "1")
    root, remote, project = setup
    gitsync.sync(True)
    git(project, "commit", "--allow-empty", "-qm", "base")
    assert call("inbox") == "Inbox empty\n"
    path = handoff(project, "claude-code")
    assert "--author" in call("ingest", code=2)
    assert path.exists()
    result = call("ingest", "--author", "claude-code")
    assert "Synced" in result and not path.exists()
    key = next((root / "inbox").iterdir()).stem
    assert key in call("inbox")
    assert "Facts (auto)" in call("show", key)
    assert "No handoff" in call("ingest", "--author", "codex")
    git(project, "commit", "--allow-empty", "-qm", "next")
    body = call("context")
    assert body.startswith(context.START) and body.endswith(context.END)
    assert "1 new commit since handoff" in body
    assert call("context", "--budget", "60").endswith(context.CUT + context.END)
    assert git(remote, "rev-parse", "main").stdout == git(root, "rev-parse", "HEAD").stdout


@pytest.mark.parametrize("author", ["", "bad_tag", "a"*65, "../tmp", "a b", "é", "-abc"])
def test_invalid_author_preserves_outbox(setup, author):
    path = handoff(setup[2], "codex")
    before = path.read_bytes()
    for args in [("ingest",), ("import", "missing.md")]:
        assert "--author" in call(*args, "--author", author, code=2)
    assert path.read_bytes() == before


def test_import_offline_and_retry(setup, tmp_path):
    root, remote, project = setup
    gitsync.sync(True)
    reply = tmp_path / "reply.md"
    reply.write_text("# mem-handoff alpha\n" + RAW.split("---\n")[-1] + "# end mem-handoff\n")
    assert "--author" in call("import", reply, code=2)
    offline = remote.rename(tmp_path / "offline.git")
    assert "then run mem sync" in call("import", reply, "--author", "chatgpt")
    offline.rename(remote)
    assert "Synced" in call("sync")
    git(root, "remote", "remove", "origin")
    assert "No origin configured" in call("import", reply, "--author", "gemini")
    assert len(list((root / "inbox").iterdir())) == 2


def test_validation_errors(setup, tmp_path):
    bad = tmp_path / "invalid.md"
    bad.write_text("invalid")
    call("import", bad, "--author", "codex", code=1)
    call("context", "--budget", "1", code=1)
    call("inbox", "--project", "../", code=1)
    call("show", "missing", code=1)
    handoff(setup[2], "gemini")
    assert "rejected" in call("ingest", "--author", "codex", code=1)


def test_contended_vault(setup):
    with gitsync.locked(setup[0]):
        assert "Vault busy" in call("context", code=1)
    assert call("context").startswith(context.START)


def test_legacy_record_keeps_its_author(setup):
    root, _, project = setup
    gitsync.sync(True)
    handoff(project, "older_client")
    ingest("older_client")
    key = next((root / "inbox").iterdir()).stem
    for args in [("inbox",), ("show", key), ("context",)]:
        assert "older_client" in call(*args)
