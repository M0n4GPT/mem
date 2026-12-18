import json
import os
from pathlib import Path
import subprocess

import pytest

import t9
from mem import diagnostics
from mem.cli import app
from test_run import cli, fake


def error(stdout="", stderr="", status=1):
    return subprocess.CompletedProcess([], status, stdout, stderr)


@pytest.mark.parametrize("cause,expected", [
    ("failed to lookup address: DNS failure", "DNS"),
    ("TLS handshake error: invalid peer certificate", "TLS"),
    ("error sending request for url (hidden)", "NETWORK"),
    ("path must be shorter than SUN_LEN", "SOCKET"),
    ("os error 1: Operation not permitted", "PERMISSION"),
    ("unable to open database", "STORE"),
    ("model_not_found", "MODEL"),
    ("401 Unauthorized", "AUTH"),
    ("403 forbidden", "FORBIDDEN"),
    ("429 Too Many Requests", "LIMIT"),
    ("panic: private error", "UNKNOWN"),
])
def test_json_error_only_allowlisted(cause, expected):
    events = [
        {"type": "thread.started", "thread_id": "sensitive-id"},
        {"type": "turn.started"},
        {"type": "item.completed", "item": {"text": "401 Unauthorized"}},
        {"type": "turn.failed", "error": {"message": cause + " private-detail"}},
    ]
    result = error("\n".join(map(json.dumps, events)),
                   "WARNING: Cannot create Codex helper binaries /Users/hidden")
    message = diagnostics.classify(result)
    assert message.startswith(f"CX-{expected} phase=FAILED exit=1 helper=blocked")
    assert all(secret not in message for secret in ("hidden", "private", "sensitive"))
    assert diagnostics.from_report(message + " /Users/hidden") == message


def test_signal_and_no_spoof():
    message = diagnostics.classify(error(status=-6))
    assert message.startswith("CX-SIGNAL phase=START exit=-6")
    assert diagnostics.from_report("CX-HIDDEN phase=START exit=1 private") is None
    assert diagnostics.from_report("CX-AUTH phase=PRIVATE exit=1 private") is None


def test_t9_summary(tmp_path, monkeypatch):
    machine = t9.Machine(tmp_path / "A")
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: error(stderr=(
        "CX-TLS phase=TURN exit=1 credentials-never-printed\nCodex 退出码 1")))
    with pytest.raises(t9.CheckFailed) as info:
        machine.mem("run")
    assert "CX-TLS phase=TURN exit=1" in str(info.value)
    assert "credentials" not in str(info.value)


def test_doctor_login_status(fake, tmp_path):
    exe = tmp_path / "fake codex"
    script = exe.read_text()
    for code in (0, 1):
        body = f'login) test "$2" = status || exit 99; echo private-account >&2; exit {code} ;;'
        exe.write_text(script.replace('case "$1" in', 'case "$1" in\n' + body))
        r = fake.invoke(app, ["doctor", "--login"])
        assert r.exit_code == code and "private-account" not in r.output
        assert ("CX-NOLOGIN phase=LOGIN" in r.output) == bool(code)


def test_login_tmpdir_is_separate(tmp_path):
    machine = t9.Machine(tmp_path / "A")
    auth = machine.home / ".config/mem/codex-home"
    auth.mkdir(parents=True, mode=0o700)
    tmp = Path(machine.env["TMPDIR"])
    assert tmp.is_dir() and not auth.resolve().is_relative_to(tmp.resolve())
    if os.environ.get("MEM_TEST_CODEX"):
        exe = Path(os.environ["MEM_TEST_CODEX"]).resolve(strict=True)
        proc = subprocess.run([exe, "login", "status"], cwd=machine.home,
                              env=dict(machine.env, CODEX_HOME=str(auth)), text=True,
                              capture_output=True, timeout=30)
        assert proc.returncode and "not logged in" in proc.stderr.lower()
        assert "cannot create codex helper binaries" not in proc.stderr.lower()


@pytest.mark.parametrize("cache_exists", [True, False])
def test_t9_login_gate_and_cleanup(tmp_path, monkeypatch, cache_exists):
    report = tmp_path / "result"
    cache = tmp_path / "Library/Caches"
    if cache_exists:
        cache.mkdir(parents=True)
    monkeypatch.setattr(t9.sys, "platform", "darwin")
    monkeypatch.setattr(t9.sys, "argv", ["t9.py", "--codex", "/bin/false", "--report", str(report)])
    monkeypatch.setattr("builtins.input", lambda *_: "y")
    steps = []
    homes = []

    def setup(relay):
        homes.append(relay.a.home.parent)
        if cache_exists:
            assert homes[0].parent == cache
        relay.auth = relay.a.home / ".config/mem/codex-home"
        relay.auth.mkdir(parents=True)

    def login(cmd, *, cwd, env, timeout):
        assert cmd[-1] == "login"
        assert not Path(env["CODEX_HOME"]).is_relative_to(Path(env["TMPDIR"]))
        steps.append(("login",))
        return error(status=0)

    def check(self, *args):
        steps.append(args)
        if "--login" in args:
            raise t9.CheckFailed("CX-LOGIN phase=LOGIN exit=1")

    monkeypatch.setattr(t9.Relay, "setup", setup)
    monkeypatch.setattr(t9.subprocess, "run", login)
    monkeypatch.setattr(t9.Machine, "mem", check)
    monkeypatch.setattr(t9, "exercise", lambda *args: pytest.fail("unexpected model request"))
    assert t9.main() == 1
    assert steps == [("doctor",), ("login",), ("doctor", "--login")]
    assert "CX-LOGIN" in report.read_text() and not homes[0].exists()
