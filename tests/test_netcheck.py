"""No external services. Only synthetic results or an explicit loopback provider."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
from threading import Thread
from types import SimpleNamespace

import pytest

import t9
from mem import isolation, netcheck


def result(status=0, stdout=""):
    return subprocess.CompletedProcess([], status, stdout, "private-test-error")


@pytest.mark.parametrize("status,output,expected", [
    (0, "401", "HTTP401"), (0, "403", "HTTP403"), (0, "200 secret", "UNKNOWN"),
    (0, "000", "UNKNOWN"), (6, "", "DNS"), (7, "", "CONNECT"), (28, "", "TIMEOUT"),
    (35, "", "TLS"), (60, "", "CERT"), (92, "", "HTTP2"), (99, "", "ERROR"),
])
def test_compare(tmp_path, monkeypatch, status, output, expected):
    calls = []
    def run(command, **kw):
        calls.append(command)
        assert command[:2] == ["/usr/bin/curl", "-q"]
        assert "--head" in command and command[-1] == "https://chatgpt.com/backend-api/codex/responses"
        assert not {"--insecure", "--location", "--netrc", "--cookie"}.intersection(command)
        if len(calls) == 1:
            assert kw["env"] == {} and kw["cwd"] == tmp_path
            return result(0, "405")
        return result(status, output)
    monkeypatch.setattr(subprocess, "run", run)
    box = SimpleNamespace(env={}, work=tmp_path, execute=run)
    assert netcheck.compare(box) == f"NET-HTTPS host=HTTP405 sandbox={expected}"
    assert len(calls) == 2


@pytest.mark.parametrize("status,detail,expected", [
    ("fail", "TLS handshake or certificate validation failed", "TLS"),
    ("fail", "connect failed", "CONNECT"),
    ("fail", "timed out", "TIMEOUT"),
    ("fail", "lookup failed", "DNS"),
    ("ok", "reachable (HTTP 401)", "OK"),
    ("fail", "private data", "FAIL"),
])
def test_native_summary(status, detail, expected):
    rows = {
        "network.provider_reachability": {"status": status, "details": {
            "ChatGPT inference URL": "https://chatgpt.com/secret " + detail}},
        "network.websocket_reachability": {"status": "warning", "details": {
            "DNS": "lookup failed (private)", "endpoint": "wss://api.openai.com/v1/private"}},
    }
    def run(command, **kw):
        assert command == ["cli", "doctor", "--network-only", "--json"]
        return result(1, json.dumps({"checks": rows, "private": "secret"}))
    assert netcheck.native(SimpleNamespace(cli="cli", execute=run)) == (expected, "DNS", "API")


@pytest.mark.parametrize("output", ["invalid private", "{}", "null", '{"checks": []}'])
def test_unknown_diagnostic(output):
    box = SimpleNamespace(cli="cli", execute=lambda *a, **kw: result(2, output))
    assert netcheck.native(box) == ("UNKNOWN", "UNKNOWN", "OTHER")


@pytest.mark.parametrize("status,consent,retry,stop", [
    ("TLS", "n", None, True), ("TLS", "y", "TLS", True), ("TLS", "y", "OK", False),
    ("TLS", "y", "UNKNOWN", True), ("CONNECT", None, None, True), ("OK", None, None, False), ("UNKNOWN", None, None, False),
])
def test_before_oauth(tmp_path, monkeypatch, status, consent, retry, stop):
    relay = t9.Relay(tmp_path, Path("/usr/bin/false"))
    relay.auth = tmp_path / "empty"
    calls, report = [], []

    def native(box):
        if calls:
            assert box.env["CODEX_CA_CERTIFICATE"] == str(isolation.SYSTEM_CA)
        else:
            assert "CODEX_CA_CERTIFICATE" not in box.env
        calls.append(1)
        return (status if len(calls) == 1 else retry), "WARN", "API"

    def ask(*a):
        assert consent
        return consent

    monkeypatch.setattr(netcheck, "compare", lambda box: "NET-HTTPS host=HTTP405 sandbox=HTTP405")
    monkeypatch.setattr(netcheck, "native", native)
    monkeypatch.setattr(isolation, "system_ca_available", lambda: True)
    monkeypatch.setattr("builtins.input", ask)
    if stop:
        with pytest.raises(t9.CheckFailed, match="before login"):
            relay.network(report.append)
    else:
        relay.network(report.append)
    assert len(calls) == (2 if retry else 1)
    assert ("MEM_T9_SYSTEM_CA" in relay.a.env) == (retry == "OK")
    assert "MEM_T9_SYSTEM_CA" not in relay.b.env
    assert "ws=WARN ws_target=API" in report[1]


def test_ca_symlink_rejected(tmp_path, monkeypatch):
    target = tmp_path / "file"
    target.write_text("temporary")
    link = tmp_path / "link"
    link.symlink_to(target)
    monkeypatch.setattr(isolation, "sys", SimpleNamespace(platform="darwin"))
    monkeypatch.setattr(isolation, "SYSTEM_CA", link)
    assert not isolation.system_ca_available()


def test_actual_doctor_loopback(tmp_path):
    if not os.environ.get("MEM_TEST_CODEX"):
        pytest.skip("requires standalone Codex CLI")
    calls = []

    class Handler(BaseHTTPRequestHandler):
        def respond(self):
            calls.append((self.command, self.headers.get("Authorization")))
            self.send_response(401)
            self.end_headers()

        do_HEAD = do_GET = do_POST = respond

        def log_message(self, *a):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        url = f"http://127.0.0.1:{server.server_port}"
        work, auth = tmp_path / "work", tmp_path / "auth"
        work.mkdir()
        auth.mkdir()
        (auth / "config.toml").write_text(f'''cli_auth_credentials_store = "file"
chatgpt_base_url="{url}/backend-api"
model_provider="localtest"
[model_providers.localtest]
name="localtest"
base_url="{url}/v1"
wire_api="responses"
supports_websockets=true
''')
        box = isolation.Sandbox(Path(os.environ["MEM_TEST_CODEX"]).resolve(strict=True), work, auth)
        box.env["OPENAI_BASE_URL"] = url + "/v1"
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            assert netcheck.native(box) == ("OK", "WARN", "OTHER")
            assert calls and all(method in ("GET", "HEAD") and auth is None for method, auth in calls)
        finally:
            server.shutdown()
            thread.join()


@pytest.mark.parametrize("answer,exit_code", [("n", 2), ("y", 0)])
def test_network_only_launcher(tmp_path, answer, exit_code):
    bins = tmp_path / ".local/bin"
    bins.mkdir(parents=True)
    (bins / "uname").write_text('#!/bin/bash\nif [[ "$1" = -m ]]; then echo arm64; else echo Darwin; fi\n')
    (bins / "python3").write_text("""#!/bin/bash
if [[ "$3" = -c ]]; then exit 0; fi
if [[ "$4" = --network ]]; then
  echo checked >> "$HOME/checked"
  echo "private fake output"
  echo "NET-HTTPS host=HTTP405 sandbox=DNS"
else
  echo "T9 offline isolation passed"
fi
""")
    for stub in bins.iterdir():
        stub.chmod(0o700)
    launcher = tmp_path / "Mem-Mac.command"
    source = Path(__file__).resolve().parents[1] / "scripts/Mem-Mac.command"
    launcher.write_text(source.read_text().replace("/opt/homebrew/bin:/usr/local/bin:", ""))
    proc = subprocess.run([os.getenv("MEM_TEST_BASH", "bash"), str(launcher), "--t9-network"],
                          env=dict(HOME=str(tmp_path), TMPDIR=str(tmp_path), PATH=str(bins)+":/usr/bin:/bin"),
                          text=True, input=answer + "\n", capture_output=True, timeout=10)
    assert proc.returncode == exit_code, proc.stdout
    report = next(tmp_path.glob("mem-result-*")).read_text()
    assert ("NET-HTTPS host=HTTP405 sandbox=DNS" in report) == (answer == "y")
    assert (tmp_path / "checked").exists() == (answer == "y")
    assert "private fake output" not in report + proc.stdout + proc.stderr


def test_only_fixed_system_ca_enters_sandbox(setup, tmp_path, monkeypatch):
    monkeypatch.setenv("CODEX_CA_CERTIFICATE", "/private/untrusted")
    monkeypatch.setenv("HTTPS_PROXY", "https://private.example")
    monkeypatch.setattr(isolation.Sandbox, "probe", lambda self: None)
    exe = tmp_path / "codex"
    monkeypatch.delenv("MEM_T9_SYSTEM_CA", raising=False)
    with isolation.isolated(exe) as box:
        assert "CODEX_CA_CERTIFICATE" not in box.env and "HTTPS_PROXY" not in box.env
    monkeypatch.setenv("MEM_T9_SYSTEM_CA", "1")
    monkeypatch.setattr(isolation, "system_ca_available", lambda: False)
    with pytest.raises(ValueError, match="system certificate"):
        with isolation.isolated(exe):
            pytest.fail("unexpected launch")
    monkeypatch.setattr(isolation, "system_ca_available", lambda: True)
    with isolation.isolated(exe) as box:
        assert box.env["CODEX_CA_CERTIFICATE"] == "/private/etc/ssl/cert.pem"
        assert "HTTPS_PROXY" not in box.env
