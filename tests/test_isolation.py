import os
from pathlib import Path
import subprocess
from types import SimpleNamespace

import pytest

from mem import isolation
import t9


@pytest.fixture
def box(tmp_path, monkeypatch):
    monkeypatch.setattr(isolation, "sys", SimpleNamespace(platform="linux"))
    work, auth = tmp_path / "work dir", tmp_path / "auth dir"
    work.mkdir()
    auth.mkdir()
    monkeypatch.setattr(isolation, "command", lambda e, w, a: ([], str(e), w, a))
    return isolation.Sandbox(Path("/bin/sh"), work, auth)


@pytest.mark.parametrize("stderr,code", [
    ("sandbox-exec: syntax error at line 24: test", "ISO-POLICY"),
    ("sandbox-exec: unbound variable", "ISO-POLICY"),
    ("sandbox-exec: Operation not permitted", "ISO-DENIED"),
    ("dyld: Library not loaded", "ISO-LOADER"),
    ("other error", "ISO-START"),
])
def test_classify_redacted(box, monkeypatch, stderr, code):
    result = subprocess.CompletedProcess([], 65, "", stderr + " /private/hidden")
    monkeypatch.setattr(box, "execute", lambda *a, **kw: result)
    with pytest.raises(ValueError, match=code) as err:
        box.check([])
    assert "hidden" not in str(err.value)
    if "24" in stderr:
        assert "line=24" in str(err.value)


@pytest.mark.parametrize("label", ["VAULT", "CONFIG", "PROJECT", "CREDENTIAL"])
def test_canary_really_opened(box, tmp_path, label):
    sentinel = tmp_path / "private file"
    sentinel.write_text("do not print")
    with pytest.raises(ValueError, match="ISO-" + label) as err:
        box.check([(label, sentinel)])
    assert "do not print" not in str(err.value)
    assert not list(box.auth.iterdir()) and not list(box.work.iterdir())


def test_write_proof_and_old_shell(box, monkeypatch, tmp_path):
    execute = box.execute
    def bash(args, **kwargs):
        args[0] = os.getenv("MEM_TEST_BASH", "/bin/bash")
        return execute(args, **kwargs)
    monkeypatch.setattr(box, "execute", bash)
    box.check([("VAULT", tmp_path / "unavailable")])
    assert not list(box.auth.iterdir()) and not list(box.work.iterdir())
    box.env["CODEX_HOME"] = str(tmp_path / "missing")
    with pytest.raises(ValueError, match="ISO-AUTH"):
        box.check([])


def test_missing_shell_and_fake_success(box, monkeypatch):
    def missing(*a, **kw):
        raise FileNotFoundError()
    monkeypatch.setattr(box, "execute", missing)
    with pytest.raises(ValueError, match="ISO-MISSING"):
        box.check([])
    result = subprocess.CompletedProcess([], 0, "WORK\nAUTH\nSHELL\nENV\nPASS\n", "")
    monkeypatch.setattr(box, "execute", lambda *a, **kw: result)
    with pytest.raises(ValueError, match="ISO-VERIFY"):
        box.check([])


def test_mac_profile_and_paths(tmp_path, monkeypatch):
    monkeypatch.setattr(isolation, "sys", SimpleNamespace(platform="darwin"))
    exe = tmp_path / "test codex"
    args, cli, work, auth = isolation.command(exe, tmp_path / "work", tmp_path / "auth")
    assert args[0] == "/usr/bin/sandbox-exec" and args[-2] == "-p"
    assert cli == str(exe)
    for key, path in (("CLI", exe), ("WORK", work), ("AUTH", auth)):
        assert f"{key}={path}" in args
    profile = args[-1]
    assert "(deny default)" in profile and "(allow default)" not in profile
    assert "file-map-executable" in profile and "(target self)" not in profile
    assert '(subpath "/System")' not in profile and '(subpath "/Users")' not in profile
    assert '(mac-policy-name "Sandbox") (mac-syscall-number 67)' in profile
    assert '(mac-policy-name "vnguard")' in profile
    assert '(subpath "/private/var/db")' not in profile
    assert '(subpath "/private/etc")' not in profile
    assert '(subpath "/private/etc/codex")' not in profile
    for path in ("config.toml", "requirements.toml", "managed_config.toml", "agents"):
        assert f'(literal "/private/etc/codex/{path}")' in profile
    assert profile.count("(") == profile.count(")")


def test_t9_keeps_code_not_stderr(tmp_path, monkeypatch):
    machine = t9.Machine(tmp_path / "A")
    msg = str(isolation.failure("POLICY", 65, 12)) + " /private/hidden"
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw:
                        subprocess.CompletedProcess([], 1, "", msg))
    with pytest.raises(t9.CheckFailed) as err:
        machine.mem("doctor")
    assert "ISO-POLICY" in str(err.value) and "line=12" in str(err.value)
    assert "hidden" not in str(err.value)


@pytest.mark.parametrize("native,control,phase", [
    (0, None, "BASH"),
    (-6, (-6, ""), "LAUNCHER"),
    (-6, (71, "sandbox-exec: execvp() of '/' failed: Permission denied"), "RUNTIME"),
    (-6, (1, "unknown error"), "NATIVE"),
])
def test_mac_abort_stages(box, monkeypatch, native, control, phase):
    monkeypatch.setattr(isolation, "sys", SimpleNamespace(platform="darwin"))
    calls = []

    def execute(args, **kw):
        calls.append(args[0])
        if args[0] == "/usr/bin/true":
            return subprocess.CompletedProcess(args, native, "", "private-log")
        if args[0] == "/":
            return subprocess.CompletedProcess(args, control[0], "", control[1])
        assert args[:4] == ["/bin/bash", "--noprofile", "--norc", "-c"]
        return subprocess.CompletedProcess(args, -6, "", "private-log")

    monkeypatch.setattr(box, "execute", execute)
    with pytest.raises(ValueError, match="ISO-ABORT") as err:
        box.check([])
    assert f"phase={phase} exit=-6 signal=SIGABRT" in str(err.value)
    assert "private-log" not in str(err.value)
    assert calls == ["/usr/bin/true", "/" if native else "/bin/bash"]


def test_mac_probe_real_shell_and_controls(box, monkeypatch, tmp_path):
    monkeypatch.setattr(isolation, "sys", SimpleNamespace(platform="darwin"))
    original = box.execute

    def shell(args, **kw):
        if args[0] == "/bin/bash":
            args[0] = os.getenv("MEM_TEST_BASH", "/bin/bash")
        return original(args, **kw)

    monkeypatch.setattr(box, "execute", shell)
    path = tmp_path / "protected"
    box.check([("VAULT", path)])
    path.write_text("synthetic")
    with pytest.raises(ValueError, match="ISO-VAULT"):
        box.check([("VAULT", path)])
    assert not list(box.auth.iterdir()) and not list(box.work.iterdir())


def test_t9_keeps_abort_stage(tmp_path, monkeypatch):
    machine = t9.Machine(tmp_path / "A")
    msg = str(isolation.failure("ABORT", -6, phase="BASH")) + " /private/hidden"
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw:
                        subprocess.CompletedProcess([], 1, "", msg))
    with pytest.raises(t9.CheckFailed) as err:
        machine.mem("doctor")
    assert "phase=BASH exit=-6 signal=SIGABRT" in str(err.value)
    assert "hidden" not in str(err.value)


def test_codex_version_abort(box, monkeypatch):
    from mem import adapters
    monkeypatch.setattr(box, "execute", lambda args, **kw:
                        subprocess.CompletedProcess(args, -6, "", "private-log"))
    with pytest.raises(ValueError, match="phase=CODEX exit=-6 signal=SIGABRT") as err:
        adapters.capabilities(box)
    assert "private-log" not in str(err.value)
