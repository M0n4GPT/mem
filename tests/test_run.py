"""Synthetic subprocess and local bare remote only."""
from pathlib import Path
import os

import pytest
from typer.testing import CliRunner

from mem import adapters, config, context, exchange, gitsync, isolation, session
from mem.cli import app


REPLY = """# mem-handoff alpha
## Completed
Prepared synthetic samples.
## Pending
Review results
## Decisions (with reasons)
Use a local repository for isolation
## Next step
Verify sample ID test-785
# end mem-handoff"""
FAKE = """#!/bin/sh
set -eu
test -z "${GITHUB_TOKEN-}${GH_TOKEN-}${SSH_AUTH_SOCK-}${GIT_ASKPASS-}${SECRET-}" || exit 80
case "$1" in
--version) echo codex-cli 0.178.0; exit ;;
--help) echo --no-alt-screen --no-daemon --sandbox; exit ;;
--no-daemon) test "$3" = read-only && test "$4" = --no-alt-screen; exit ;;
exec) if [ "$2" = --help ]; then
    echo --ephemeral --skip-git-repo-check --output-last-message --sandbox stdin
    exit
  fi ;;
*) exit 89 ;;
esac
test "$4" = -s && test "$5" = read-only && test "$6" = -o && test "$8" = - || exit 88
case "$*" in *test-785*) exit 90;; esac
prompt=$(cat)
case "$prompt" in
  *UNAUTHORIZED*) echo "401 Unauthorized private-error" >&2; exit 1 ;;
  *FAIL*) echo private-error >&2; exit 17 ;;
  *EMPTY*) exit 0 ;;
  *NONE*) echo NO_HANDOFF > "$7"; exit ;;
  *PLAIN*) echo unstructured > "$7"; exit ;;
  *SECRET*) echo ghp_'012345678901234567890123456789' > "$7"; exit ;;
  *SECOND*) case "$prompt" in *test-785*"Facts (auto)"*) ;; *) exit 81;; esac ;;
  *PROFILE*) case "$prompt" in *test-785*) exit 82;; *"[profile]"*) echo ok > "$7"; exit;; *) exit 83;; esac ;;
  *CLEAN*) case "$prompt" in *mem-data*) exit 84;; *) echo ok > "$7"; exit;; esac ;;
esac
case "$prompt" in *"<mem-data>"*"</mem-data>"*"# mem-handoff alpha"*) ;; *) exit 85;; esac
cat > "$7" <<'EOF'
""" + REPLY + """
EOF
"""


@pytest.fixture
def cli(setup, tmp_path, monkeypatch):
    gitsync.sync(True)
    exe = tmp_path / "fake codex"
    exe.write_text(FAKE)
    exe.chmod(0o700)
    with config.config_file().open("a") as f:
        f.write(f'[codex]\nexecutable = "{exe}"\n')
    for k in ("GITHUB_TOKEN", "GH_TOKEN", "SSH_AUTH_SOCK", "GIT_ASKPASS", "SECRET"):
        monkeypatch.setenv(k, "synthetic")
    return CliRunner()


@pytest.fixture
def fake(cli, monkeypatch):
    # Unit tests of the adapter and pipeline. Real confinement is tested separately.
    monkeypatch.setattr(isolation, "command", lambda exe, work, auth: ([], str(exe), work, auth))
    monkeypatch.setattr(isolation.Sandbox, "probe", lambda self: None)
    return cli


def batch(cli, task, *options):
    return cli.invoke(app, ["run", "codex", *options, "--batch", "-"], input=task)


def test_relay(fake, setup):
    v, remote, p = setup
    before = config.git(remote, "rev-parse", "main:profile.md").stdout
    for task in ("FIRST", "SECOND"):
        r = batch(fake, task)
        assert r.exit_code == 0 and "Synced" in r.output and "inbox/" in r.output, r.output
    assert "test-785" in context.build()
    assert len(list((v / "inbox").iterdir())) == 2
    assert config.git(remote, "rev-parse", "main:profile.md").stdout == before
    assert not config.git(p, "status", "--porcelain").stdout
    assert not list((p / ".mem/outbox").iterdir())


@pytest.mark.parametrize("task,code,notice", [
    ("EMPTY", 0, "mem handoff --manual"), ("NONE", 0, "mem handoff --manual"),
    ("UNAUTHORIZED", 1, "401 authentication failed"), ("FAIL", 17, "Nothing saved"), ("PLAIN", 1, "Handoff identifier"), ("SECRET", 1, "Possible credential")])
def test_failures(fake, setup, task, code, notice):
    r = batch(fake, task)
    assert r.exit_code == code and notice in r.output, r.output
    assert "private-error" not in r.output and "ghp_" not in r.output
    assert not list((setup[0] / "inbox").iterdir())


def test_modes(fake, setup, monkeypatch):
    assert batch(fake, "FIRST").exit_code == 0
    assert batch(fake, "PROFILE", "--profile").exit_code == 0
    assert fake.invoke(app, ["run", "codex"]).exit_code == 1
    assert "--manual" in fake.invoke(app, ["run", "codex", "--allow-argv"]).output
    assert fake.invoke(app, ["run", "gemini", "--clean"]).exit_code == 1
    monkeypatch.setattr(gitsync, "sync", lambda: pytest.fail("unexpected sync"))
    assert batch(fake, "CLEAN", "--clean").exit_code == 0
    for opts in (("--budget", "1"), ("--project", "beta"), ("--clean", "--profile")):
        assert batch(fake, "FIRST", *opts).exit_code == 1
    assert len(list((setup[0] / "inbox").iterdir())) == 1


def test_lock_and_stale_outbox(fake, setup):
    with session.checkout():
        assert "Another session" in batch(fake, "FIRST").output
        assert "Another session" in fake.invoke(app, ["ingest", "--author", "codex"]).output
    out = setup[2] / ".mem/outbox/handoff.md"
    out.write_text("keep")
    assert "mem ingest" in batch(fake, "FIRST").output
    assert out.read_text() == "keep"


def test_link_safety(fake, setup):
    p = setup[2]
    (p / ".mem/outbox").rmdir()
    (p / ".mem/outbox").symlink_to(setup[0])
    assert batch(fake, "FIRST").exit_code == 1


def test_offline(fake, setup):
    setup[1].rename(setup[1].with_name("offline"))
    assert "Saved locally" in batch(fake, "FIRST").output
    assert "test-785" in context.build()


def test_doctor(fake, tmp_path):
    assert fake.invoke(app, ["doctor"]).exit_code == 0
    exe = tmp_path / "fake codex"
    exe.write_text(FAKE.replace("--ephemeral", ""))
    result = fake.invoke(app, ["doctor"])
    assert result.exit_code == 1 and "--ephemeral" in result.output


def test_sandbox_fails_closed(cli, monkeypatch):
    monkeypatch.setattr(isolation, "command", lambda e, w, a: ([], str(e), w, a))
    r = batch(cli, "FIRST")
    assert r.exit_code == 1 and "isolation failed" in r.output


def test_real_isolation(cli, setup, tmp_path):
    # Opt in on a host that supports sandbox-exec or bwrap. Never silently downgrade.
    if os.getenv("MEM_TEST_SANDBOX") != "1":
        pytest.skip("set MEM_TEST_SANDBOX=1 to require host sandbox support")
    (tmp_path / ".git-credentials").write_text("synthetic")
    sentinel = tmp_path / "host-only"
    sentinel.write_text("synthetic")
    exe = adapters.executable("codex")
    exe.write_text(FAKE.replace("set -eu", f"""set -eu
if cat '{sentinel}' >/dev/null 2>&1; then exit 91; fi
if touch '{sentinel}.bad' 2>/dev/null; then exit 92; fi"""))
    for task in ("FIRST", "SECOND"):
        r = batch(cli, task)
        assert r.exit_code == 0 and "inbox/" in r.output, r.output
    assert not Path(str(sentinel) + ".bad").exists()


def test_app(setup, tmp_path):
    cli = CliRunner()
    gitsync.sync(True)
    dest = tmp_path / "chat.md"
    export = ["export", "--output", str(dest)]
    assert cli.invoke(app, export).exit_code == 0
    text = dest.read_text()
    assert text.index("</mem-data>") < text.index("# mem-handoff alpha")
    assert dest.stat().st_mode & 0o077 == 0
    assert cli.invoke(app, export).exit_code == 1
    assert cli.invoke(app, ["export", "--output", "tracked.md"]).exit_code != 0
    reply = tmp_path / "return.md"
    for data in (REPLY.replace("alpha", "wrong"), REPLY.replace("# end mem", "## Facts (auto)\nfake\n# end mem"),
                 REPLY + "extra", REPLY.split("# end mem")[0],
                 "no", REPLY + "\nghp_" + "x"*36, REPLY + REPLY):
        reply.write_text(data)
        assert cli.invoke(app, ["import", str(reply), "--author", "chatgpt"]).exit_code == 1
    assert not list((setup[0] / "inbox").iterdir())
    reply.write_text(REPLY)
    r = cli.invoke(app, ["import", str(reply), "--author", "chatgpt"])
    assert r.exit_code == 0 and "Synced" in r.output
    history = exchange.export_context()
    assert all(key in history for key in ("test-785", "chatgpt | unverified", "Facts (auto)"))


def test_app_to_codex_and_back(fake, tmp_path):
    reply = tmp_path / "app.md"
    reply.write_text(REPLY)
    assert fake.invoke(app, ["import", str(reply), "--author", "chatgpt"]).exit_code == 0
    result = batch(fake, "SECOND")
    assert result.exit_code == 0, result.output
    exported = fake.invoke(app, ["export", "--project", "alpha"])
    assert exported.exit_code == 0
    assert "chatgpt | unverified" in exported.output
    assert "codex | unverified" in exported.output
    assert exported.output.count("## Facts (auto)") == 2


def test_interactive_argv_opt_in(fake, monkeypatch):
    calls = []
    original = isolation.Sandbox.execute

    def record(self, args, **kwargs):
        if "--no-daemon" in args:
            calls.append(args)
        return original(self, args, **kwargs)

    monkeypatch.setattr(isolation.Sandbox, "execute", record)
    assert batch(fake, "FIRST").exit_code == 0
    assert fake.invoke(app, ["run", "codex"]).exit_code == 1
    assert not calls
    assert fake.invoke(app, ["run", "codex", "--allow-argv"]).exit_code == 0
    assert "test-785" in calls[-1][-1]
    assert fake.invoke(app, ["run", "codex", "--clean"]).exit_code == 0
    assert calls[-1][-1] == "--no-alt-screen"


@pytest.mark.parametrize("url", [
    "https://account:synthetic-value@GitHub.com/demo/private-example.git",
    "git@github.com:demo/private-example.git",
    "ssh://git@ssh.github.com:443/demo/private-example.git",
    "git://github.com/demo/private-example.git",
])
def test_doctor_private_data_stays_local(fake, setup, monkeypatch, url):
    root, _, _ = setup
    (root / "imports").mkdir(exist_ok=True)
    config.git(root, "remote", "set-url", "origin", url)
    original = config.git

    def local_only(repo, *args, **kwargs):
        if repo == root:
            assert args[0] in ("remote", "-c", "rev-list")
            if args[0] == "remote" and len(args) > 1:
                assert args[1] == "get-url"
        return original(repo, *args, **kwargs)

    monkeypatch.setattr(config, "git", local_only)
    monkeypatch.setattr(gitsync, "network", lambda *a: pytest.fail("unexpected network call"))
    result = fake.invoke(app, ["doctor"])
    assert result.exit_code == 0 and not result.stdout
    assert result.stderr.count("Privacy ·") == 2
    assert "imports/ may contain original conversations" in result.stderr
    assert "Verify repository visibility" in result.stderr
    assert "offline check" in result.stderr
    assert all(text not in result.stderr for text in ("synthetic-value", "private-example", url))


@pytest.mark.parametrize("url", [
    "https://github.com.example.org/demo/repo",
    "https://github.com@example.org/repo",
    "file:///example/github.com/demo",
    "git@example.org:github.com/demo",
    "ssh://[invalid",
])
def test_doctor_other_hosts(fake, setup, url):
    root, _, _ = setup
    config.git(root, "remote", "set-url", "origin", url)
    result = fake.invoke(app, ["doctor"])
    assert result.exit_code == 0
    assert "Privacy ·" not in result.stderr


def test_doctor_checks_extra_push_destinations_before_sync_error(fake, setup):
    root, _, _ = setup
    config.git(root, "remote", "remove", "origin")
    config.git(root, "remote", "add", "mirror", "https://example.org/demo")
    for host in ("example.org", "github.com"):
        config.git(root, "remote", "set-url", "--add", "--push", "mirror",
                   f"https://{host}/demo/archive")
    (root / "imports").mkdir(exist_ok=True)
    (root / "imports/private.md").write_text("synthetic-private-message")
    result = fake.invoke(app, ["doctor"])
    assert result.exit_code == 1 and "Uncommitted changes" in result.stderr
    assert result.stderr.count("Privacy ·") == 2
    assert "synthetic-private-message" not in result.stderr and "private.md" not in result.stderr


def test_doctor_local_import_only(fake, setup):
    root, _, _ = setup
    config.git(root, "remote", "remove", "origin")
    (root / "imports").mkdir(exist_ok=True)
    result = fake.invoke(app, ["doctor"])
    assert result.exit_code == 0 and "Local only" in result.stderr
    assert "original conversations" in result.stderr and "GitHub" not in result.stderr
