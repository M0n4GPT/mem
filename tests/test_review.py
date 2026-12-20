from pathlib import Path
import pytest
from typer.testing import CliRunner

from mem import config, context, gitsync, ingest, review, vault
from mem.cli import app
from mem.config import git
from test_vault import RAW, NOW


def head(v):
    return git(v, "rev-parse", "HEAD").stdout.strip()


def add(p, raw=RAW):
    (p / ".mem/outbox/handoff.md").write_text(raw)
    result = ingest.ingest("codex", NOW)
    return Path(result.split(". ", 1)[0]).stem


@pytest.fixture
def pending(setup):
    v, remote, p = setup
    gitsync.sync(True)
    key = add(p)
    return v, remote, p, key


def test_listing(pending):
    v, _, p, key = pending
    second = add(p, RAW.replace("unverified", "proposed"))
    cli = CliRunner()
    r = cli.invoke(app, ["inbox", "--project", "alpha"])
    assert r.exit_code == 0 and all(k in r.output for k in
            (key, second, "alpha", "codex", "unverified", "proposed", "Expired"))
    assert "Inbox empty" in review.inbox("other")
    r = cli.invoke(app, ["show", key[-16:-8]])
    assert r.exit_code == 0 and "Facts (auto)" in r.output and "done" in r.output
    for invalid in (key[:10], "../" + key, "missing", ""):
        assert cli.invoke(app, ["show", invalid]).exit_code == 1


def test_prepare_commit(pending):
    v, remote, p, key = pending
    with gitsync.locked(v):
        plan = review.prepare(v, key, "projects/alpha.md")
        assert "Facts (auto)" not in plan.preview()
        rev = review.commit(v, plan)
    assert rev == head(v)
    assert (v / plan.archive).read_text() == plan.raw
    assert not (v / plan.source).exists()
    assert (v / plan.target).read_text() == plan.addition
    assert not git(v, "status", "--porcelain").stdout
    assert head(remote) != rev
    assert "archive/promoted" in review.show(key)
    assert "Inbox empty" in review.inbox()
    assert "done" in context.build()


@pytest.mark.parametrize("target", ["projects/alpha.md", "profile.md", None])
def test_confirm_and_cancel(pending, target):
    v, remote, p, key = pending
    args = ["promote", key, "--to", target] if target else ["reject", key]
    cli = CliRunner()
    start = head(v)
    raw = (v / "inbox" / (key + ".md")).read_bytes()
    for answer in ("n", ""):
        out = cli.invoke(app, args, input=answer + "\n")
        assert out.exit_code == 0 and "Cancelled" in out.output, out.output
        assert "origin/main" in out.output and "done" in out.output
        assert head(v) == start == head(remote)
        assert not (v / "archive").exists()
    out = cli.invoke(app, args, input="y\n")
    assert out.exit_code == 0 and "Pushed" in out.output, out.output
    assert head(v) == head(remote) != start
    folder = "promoted" if target else "rejected"
    archived = f"archive/{folder}/{key}.md"
    changed = set(git(v, "diff", "--name-only", "--no-renames", start, "HEAD").stdout.splitlines())
    expected = {archived, f"inbox/{key}.md"}
    if target:
        expected.add(target)
        text = (v / target).read_text()
        assert all(k in text for k in ("done", "codex", key, "Source", "verify"))
        assert "Facts (auto)" not in text and "Facts (auto)" not in out.output
        assert "done" in context.build()
    else:
        assert "done" not in context.build(now=NOW)
    assert changed == expected
    assert (v / archived).read_bytes() == raw
    assert archived.rsplit("/", 1)[0] in review.show(key)
    after = head(v)
    assert "Already archived" in cli.invoke(app, args, input="y\n").output
    assert head(v) == after
    assert gitsync.sync() == "Synced"


def test_wrong_targets(pending):
    v, _, _, key = pending
    for dest in ("", "INDEX.md", ".git/config", "/tmp/bad", "projects/beta.md",
                 "projects/../profile.md", "archive/x.md", "../profile.md"):
        with pytest.raises(ValueError, match="Choose"):
            review.decide(key, dest, False, lambda *_: pytest.fail())
    assert not git(v, "status", "--porcelain").stdout


def test_only_local(pending):
    v, remote, _, key = pending
    before = head(remote)
    result = CliRunner().invoke(app, ["reject", key, "--local"], input="y\n")
    assert result.exit_code == 0 and "No push" in result.output
    assert head(v) != before
    with pytest.raises(ValueError):
        gitsync.sync()
    assert head(remote) == before


def test_no_remote(pending):
    v, remote, _, key = pending
    git(v, "remote", "remove", "origin")
    result = CliRunner().invoke(app, ["reject", key], input="y\n")
    assert result.exit_code == 0 and "No push" in result.output
    assert head(v) != head(remote)


def approve(*_):
    return True


@pytest.mark.parametrize("change", ["source", "target", "stage", "head", "origin"])
def test_changed_during_confirmation(pending, change):
    v, remote, p, key = pending
    start = head(remote)

    def mutate(preview, action):
        assert str(remote) in action and key in preview
        if change == "source":
            (v / "inbox" / f"{key}.md").write_text("replaced")
        elif change == "target":
            (v / "profile.md").write_text("replaced")
        elif change == "stage":
            (v / "other").write_text("not reviewed")
            git(v, "add", "other")
        elif change == "head":
            git(v, "commit", "-qm", "new", "--allow-empty")
        else:
            git(v, "remote", "set-url", "origin", str(p))
        return True

    with pytest.raises(ValueError):
        review.decide(key, "profile.md", False, mutate)
    assert not (v / "archive").exists()
    assert head(remote) == start
    if change == "stage":
        assert git(v, "diff", "--cached", "--name-only").stdout.strip() == "other"


def test_second_device_rejects_during_preview(pending, monkeypatch):
    v, remote, p, key = pending
    other = v.parent / "reviewer"
    git(p, "clone", str(remote), str(other))
    start = head(v)

    def concurrent(*_):
        with monkeypatch.context() as ctx:
            ctx.setattr(config, "vault", lambda: other)
            assert "Pushed" in review.decide(key, None, False, approve)
        return True

    with pytest.raises(ValueError, match="differ"):
        review.decide(key, "profile.md", False, concurrent)
    assert head(v) == start
    assert head(remote) == head(other) != start
    assert gitsync.sync() == "Synced"
    assert "archive/rejected" in review.show(key)
    assert "done" not in context.build(now=NOW)


def test_no_auto_push_after_push_failure(pending, monkeypatch):
    v, remote, _, key = pending
    old = head(remote)
    network = gitsync.network
    with monkeypatch.context() as ctx:
        ctx.setattr(gitsync, "network", lambda root, *args:
                    None if args[0] == "push" else network(root, *args))
        with pytest.raises(ValueError, match="Push unconfirmed"):
            review.decide(key, "profile.md", False, approve)
    assert head(v) != old and head(remote) == old
    assert "archive/promoted" in review.show(key)
    with pytest.raises(ValueError):
        gitsync.sync()
    assert head(remote) == old


def test_offline_before_commit(pending):
    v, remote, _, key = pending
    start = head(v)
    remote.rename(remote.with_name("offline.git"))
    with pytest.raises(ValueError, match="before commit"):
        review.decide(key, "profile.md", False, approve)
    assert head(v) == start and "inbox" in review.show(key)


def test_replayed_outbox(pending):
    v, remote, p, key = pending
    review.decide(key, None, False, approve)
    after = head(v)
    out = p / ".mem/outbox/handoff.md"
    out.write_text(RAW)
    assert "Duplicate skipped" in ingest.ingest("codex", NOW)
    assert not out.exists() and head(v) == head(remote) == after
    assert "Inbox empty" in review.inbox()


def test_failed_commit_preserves_checkout(pending, monkeypatch):
    v, _, p, key = pending
    orig = review.git
    before = head(v)

    def fail(root, *args, **kwargs):
        if "commit-tree" in args:
            raise OSError("simulated")
        return orig(root, *args, **kwargs)

    monkeypatch.setattr(review, "git", fail)
    with pytest.raises(OSError):
        review.decide(key, "profile.md", False, approve)
    assert head(v) == before
    assert git(v, "status", "--porcelain").stdout == ""
    assert not (v / "archive").exists()


@pytest.mark.parametrize("folder", ["archive", "projects", "archive/promoted"])
def test_symlink(pending, folder):
    v, _, p, key = pending
    path = v / folder
    if path.exists():
        path.rmdir()
    path.parent.mkdir(exist_ok=True)
    path.symlink_to(p)
    with pytest.raises(ValueError):
        review.decide(key, "projects/alpha.md", False, approve)
    assert not (p / "alpha.md").exists() and not (p / f"{key}.md").exists()


def test_privacy(pending):
    v, _, p, key = pending
    secret = "ghp_" + "x" * 36
    cli = CliRunner()
    git(v, "remote", "set-url", "origin", f"https://{secret}@example.invalid/vault")
    result = cli.invoke(app, ["reject", key], input="y\n")
    assert result.exit_code and secret not in result.output
    path = v / f"inbox/{key}.md"
    path.write_text(path.read_text() + secret)
    for args in (["show", key], ["inbox"]):
        out = cli.invoke(app, args)
        assert out.exit_code and secret not in out.output


def test_unpublished_changes_not_pushed(pending):
    v, remote, _, key = pending
    before = head(remote)
    (v / "profile.md").write_text("private notes")
    git(v, "commit", "-qam", "not reviewed")
    with pytest.raises(ValueError, match="differ"):
        review.decide(key, None, False, approve)
    assert head(remote) == before


def test_append_two_and_promote_proposal(pending):
    v, remote, p, key = pending
    proposal = add(p, RAW.replace("unverified", "proposed").replace("done", "long term"))
    assert "long term" not in context.build(now=NOW)
    for item in (key, proposal):
        assert "Pushed" in review.decide(item, "projects/alpha.md", False, approve)
    text = (v / "projects/alpha.md").read_text()
    assert text.count("Source") == 2 and text.index(key) < text.index(proposal)
    assert "long term" in context.build(now=NOW)
    assert "Facts (auto)" not in context.build(now=NOW)
    assert head(remote) == head(v)


def test_prevent_duplicate_provenance(pending):
    v, remote, p, key = pending
    (v / "profile.md").write_text("source " + key)
    git(v, "commit", "-qam", "already promoted")
    with pytest.raises(ValueError, match="Source already promoted"):
        review.decide(key, "profile.md", True, approve)


def test_fake_terminal_prompt_blocked(pending):
    v, _, _, key = pending
    path = v / "inbox" / f"{key}.md"
    path.write_text(path.read_text() + "\x1b[2J")
    with pytest.raises(ValueError, match="control characters"):
        review.show(key)


def test_promotion_cost_snapshot(pending):
    v, _, _, key = pending
    with config.config_file().open("a") as f:
        f.write("\n[context]\nwarn_chars = 20\n")
    plan = review.prepare(v, key, "projects/alpha.md")
    assert plan.cost in plan.preview()
    assert plan.cost == """Profile and project files for alpha, including formatting (estimated tokens)
Before 41 (1.0%) → after 100 (2.5%) (+59) of the default 4000-token budget.
These files load before preferences and handoffs. Each promotion adds recurring cost.
Warning: projects/alpha.md exceeds 20 characters (225). Promoting more content increases the cost of every load that includes this file."""
    assert "Warning: profile.md exceeds" in review.prepare(v, key, "profile.md").preview()
    assert review.prepare(v, key, None).cost == ""
