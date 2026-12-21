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
    ("error sending request for url (hidden)", "SEND"),
    ("stream disconnected before completion", "STREAM"),
    ("websocket handshake failed", "WEBSOCKET"),
    ("connection reset by peer", "RESET"),
    ("connection refused", "REFUSED"),
    ("http/2 error", "HTTP"),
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
        "CX-TLS phase=TURN exit=1 credentials-never-printed\nCodex exit code 1")))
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
    monkeypatch.setattr(t9.sys, "argv", ["t9.py", "--codex", "/usr/bin/false", "--report", str(report)])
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
    monkeypatch.setattr(t9.Relay, "prelogin", lambda self: steps.append(("prelogin",)))
    monkeypatch.setattr(t9.Relay, "network", lambda self, report: steps.append(("network",)))
    monkeypatch.setattr(t9, "access_summary", lambda box: " auth=MISSING")
    monkeypatch.setattr(t9.subprocess, "run", login)
    monkeypatch.setattr(t9.Machine, "mem", check)
    monkeypatch.setattr(t9, "exercise", lambda *args: pytest.fail("unexpected model request"))
    assert t9.main() == 1
    assert steps == [("doctor",), ("prelogin",), ("network",), ("login",), ("doctor", "--login")]
    assert "CX-LOGIN" in report.read_text() and "auth=MISSING" in report.read_text()
    assert not homes[0].exists()


@pytest.mark.parametrize("msg,expected", [
    ("Error loading configuration: Operation not permitted (os error 1)", "CONFIGREAD"),
    ("Failed to read requirements file /etc/codex/requirements.toml: Permission denied", "SYSTEMCFG"),
    ("error checking login status: Operation not permitted", "LOGINREAD"),
    ("cannot open /hidden/auth.json: Permission denied", "AUTHFILE"),
    ("CODEX_HOME: read-only file system", "HOMEDIR"),
    ("Operation not permitted", "PERMISSION"),
])
def test_denial_scope(msg, expected):
    report = diagnostics.classify(error(stderr=msg + " private-name"), login=True)
    assert report.startswith(f"CX-{expected} phase=LOGIN exit=1")
    assert "private-name" not in report and "/" not in report
    assert diagnostics.from_report(report) == report


@pytest.mark.parametrize("status,stderr,expected", [
    (1, "Not logged in\n", None),
    (0, "Logged in", "Unexpected login"),
    (1, "Error loading configuration: Permission denied", "CX-CONFIGREAD phase=PRELOGIN"),
    (1, "Permission denied\nNot logged in", "Pre-login check failed"),
    (2, "Not logged in", "Pre-login check failed"),
    (1, "arbitrary private output", "CX-NOLOGIN phase=PRELOGIN"),
])
def test_t9_before_browser(status, stderr, expected, tmp_path, monkeypatch):
    report = tmp_path / "report"
    monkeypatch.setattr(t9.sys, "argv", ["t9.py", "--codex", "/usr/bin/false", "--report", str(report)])
    monkeypatch.setattr(t9.Relay, "setup", lambda self: setattr(self, "auth", self.a.home))
    monkeypatch.setattr(t9.Machine, "mem", lambda self, *args: None)
    monkeypatch.setattr(t9.Sandbox, "check", lambda *args: None)
    monkeypatch.setattr(t9, "access_summary", lambda box: "")
    def invoke(box, args, **kwargs):
        assert args[1:] == ["login", "status"] and kwargs["capture_output"]
        return error(stderr=stderr, status=status)
    monkeypatch.setattr(t9.Sandbox, "execute", invoke)
    monkeypatch.setattr(t9.subprocess, "run", lambda *a, **kw: pytest.fail("unexpected browser"))
    def confirm(*args):
        assert expected is None
        return "n"
    monkeypatch.setattr("builtins.input", confirm)
    assert t9.main() == (1 if expected else 2)
    text = report.read_text()
    assert (expected or "Pre-login check passed") in text
    assert "private" not in text


def test_access_checks_redact_and_recognize_missing(tmp_path, monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(t9, "sys", SimpleNamespace(platform="darwin"))
    (tmp_path / "config.toml").write_text("synthetic-private")
    (tmp_path / "agents").mkdir()
    def invoke(args, **kw):
        args[0] = os.getenv("MEM_TEST_BASH", "/bin/bash")
        args[-1] = args[-1].replace("/etc/codex/", "./")
        return subprocess.run(args, cwd=tmp_path, text=True, env={"CODEX_HOME": str(tmp_path)}, **kw)
    summary = t9.access_summary(SimpleNamespace(execute=invoke))
    assert summary == " managed=MISSING requirements=MISSING system=OPEN agents=OPEN config=OPEN auth=MISSING"
    def bad_output(*args, **kw):
        return error(stdout="OPEN\nDENIED\nprivate\nOPEN\nOPEN\nOPEN", status=0)
    assert t9.access_summary(SimpleNamespace(execute=bad_output)) == " pathcheck=UNKNOWN"
