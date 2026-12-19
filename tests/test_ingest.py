import pytest
from mem import gitsync, vault
from mem.config import git
from mem.ingest import ingest, manual
from test_vault import RAW, NOW


def test_replay(setup, monkeypatch):
    v, remote, p = setup
    gitsync.sync(True)
    src = p / ".mem/outbox/handoff.md"
    src.write_text(RAW)
    original = vault.publish
    def crash(path, text):
        original(path, text)
        raise OSError
    with monkeypatch.context() as ctx:
        ctx.setattr(vault, "publish", crash)
        with pytest.raises(OSError):
            ingest("codex", NOW)
    assert src.exists()
    assert "Synced" in ingest("codex", NOW)
    assert not src.exists()
    assert len(list((v / "inbox").glob("*"))) == 1
    assert "Facts (auto)" in next((v / "inbox").iterdir()).read_text()
    assert "No handoff" in ingest("codex", NOW)
    assert git(remote, "log", "-1", "--format=%s").stdout.startswith("Append")


@pytest.mark.parametrize("case", ["token", "git", "project", "invalid", "author"])
def test_reject(setup, case):
    v, _, p = setup
    token = "ghp_" + "Y"*36
    if case == "git":
        git(p, "commit", "--allow-empty", "-qm", token)
    raw = dict(token=RAW+token, git=RAW, project=RAW.replace("alpha","beta"),
               invalid="oops", author=RAW.replace("codex","gemini"))[case]
    src = p / ".mem/outbox/handoff.md"
    src.write_text(raw)
    with pytest.raises(ValueError) as err:
        ingest("codex", NOW)
    assert token not in str(err.value)
    assert not src.exists() and not list((v / "inbox").iterdir())
    assert next((p / ".mem/rejected").iterdir()).read_text() == raw


def test_link_refusal(setup):
    v, _, p = setup
    (p / ".mem/outbox/handoff.md").symlink_to(v / "profile.md")
    with pytest.raises(ValueError):
        ingest("codex", NOW)
    assert (v / "profile.md").read_text() == "# profile\n"


def test_manual(setup):
    gitsync.sync(True)
    assert "Synced" in manual(RAW.split("---\n")[-1])
