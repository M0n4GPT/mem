from pathlib import Path
import os
import re
import subprocess
import pytest


@pytest.mark.parametrize("case", ["pass", "wrong", "public", "401", "missing", "download", "bad_hash", "decline", "broken", "codex_only", "eof", "stdout", "extra", "write_fail", "no_reply", "conflict"])
def test_launcher(tmp_path, case):
    launcher = tmp_path / "Mem-Mac.command"
    if case in ("codex_only", "eof"):
        launcher = tmp_path / "Mem-Codex.command"
    source = Path(__file__).resolve().parents[1] / "scripts/Mem-Mac.command"
    # Restrict the test to stubs even if a real GitHub CLI is installed.
    launcher.write_text(source.read_text().replace('/opt/homebrew/bin:/usr/local/bin:', ''))
    bins = tmp_path / ".local/bin"
    bins.mkdir(parents=True)
    for name, body in {
        "uname": 'if [[ "$1" = -m ]]; then echo arm64; else echo Darwin; fi',
        "sleep": "exec /bin/sleep 0.05",
        "uuidgen": "echo test-$RANDOM",
        "gh": """
if [[ "$1" == --version ]]; then echo gh; exit; fi
if [[ "$1" == auth && "$2" == status ]]; then exit 1; fi
if [[ "$1" == auth && "$2" == login ]]; then touch "$HOME/gh-ok"; exit 0; fi
echo "$*" >> "$HOME/actions"
if [[ "$2" == user ]]; then
  if [[ "$CASE" == download && ! -f "$HOME/gh-ok" ]]; then exit 1; fi
  if [[ "$CASE" == wrong ]]; then echo wrong; else echo M0n4GPT; fi
elif [[ "$1" == repo ]]; then
  [[ "$4" == --private ]] || exit 2
  touch "$HOME/${3#*/}"
elif [[ "$3" == --silent ]]; then
  [[ -f "$HOME/${2##*/}" || "$CASE" == public ]] || { echo 'HTTP 404' >&2; exit 1; }
elif [[ "$CASE" == public ]]; then
  echo UNSAFE
else
  echo "${2#repos/}"
fi
""",
        "codex": """
if [[ "$1" == --version ]]; then echo 'codex-cli 1.2.3'; exit; fi
if [[ "$1" == login ]]; then
  if [[ "$2" == status && "$CASE" == download ]]; then exit 1; fi
  touch "$HOME/logged-in"
  exit 0
fi
echo "$PWD" >> "$HOME/projects"
if [[ "$CASE" == 401 ]]; then echo '401 Unauthorized secret-should-be-hidden' >&2; exit 1; fi
if [[ -e .mem/CONTEXT.md ]]; then
  [[ "$6" != *canary=* ]] || exit 2
  sed -n 's/^canary=//p' .mem/CONTEXT.md > "$5"
else
  printf '%s\\n' "$6" | sed -n 's/^canary=//p' > "$5"
fi
if [[ "$CASE" != missing || "$PWD" != */exclude ]]; then
  cp "$5" .mem/outbox/handoff.md
fi
if [[ "$PWD" == */prompt ]]; then
  case "$CASE" in
    stdout) cat "$5"; rm "$5" ;;
    extra) echo secret-should-be-hidden >> "$5" ;;
    write_fail) rm .mem/outbox/handoff.md ;;
    no_reply) cat "$5" >&2; rm "$5" ;;
    conflict) cat "$5"; echo "different" > "$5" ;;
  esac
fi
exit 0
"""
    }.items():
        p = bins / name
        p.write_text("#!/bin/bash\n" + body)
        p.chmod(0o700)
    # Construct pinned test archives, never download or run real clients.
    import hashlib
    import tarfile
    import zipfile

    text = launcher.read_text().replace("/Applications/Codex.app", "/absent/Codex.app")
    if case in ("download", "bad_hash", "decline", "broken", "codex_only", "eof"):
        text = text.replace('for candidate in "$(type -P "$tool" || true)" "$@";',
                            'for candidate in "$HOME/.local/bin/$tool";')
        gh = tmp_path / "gh_2.108.0_macOS_arm64.zip"
        codex = tmp_path / "codex-aarch64-apple-darwin.tar.gz"
        with zipfile.ZipFile(gh, "w") as z:
            z.write(bins / "gh", "gh_2.108.0_macOS_arm64/bin/gh")
        with tarfile.open(codex, "w:gz") as t:
            t.add(bins / "codex", "codex-aarch64-apple-darwin")
        for asset in (gh, codex):
            digest = hashlib.sha256(asset.read_bytes()).hexdigest()
            text = re.sub(r"(asset=" + re.escape(asset.name) + r"\s+expected=)[a-f0-9]+",
                          lambda m: m[1] + digest, text)
        for tool in ("gh", "codex"):
            if case == "broken":
                (bins / tool).write_text("#!/bin/bash\nexit 126\n")
            else:
                (bins / tool).unlink()
        if case == "bad_hash":
            gh.write_bytes(b"wrong")
            codex.write_bytes(b"wrong")
    launcher.write_text(text)
    (bins / "curl").write_text("""#!/bin/bash
echo download >> "$HOME/requests"
for f in "$@"; do target="$f"; done
cp "$HOME/${target##*/}" "$target"
""")
    (bins / "curl").chmod(0o700)
    env = dict(os.environ, CASE=case, TMPDIR=str(tmp_path), PATH=str(bins)+":/usr/bin:/bin")
    answers = ("n\n" if case == "decline" else "y\n")*4
    if case == "codex_only":
        answers = "\nY\n"
    if case == "eof":
        answers = ""
    proc = subprocess.run([os.getenv("MEM_TEST_BASH", "bash"), str(launcher)], env=env, capture_output=True,
                          text=True, input=answers, timeout=30)
    assert (proc.returncode == 0) == (case in ("pass", "download", "broken", "codex_only", "stdout")), (proc.stdout, proc.stderr)
    report = next(tmp_path.glob("mem-result-*")).read_text()
    assert "Mem-Mac v2.5 / arm64。" in report
    assert "unbound variable" not in proc.stderr
    assert not list(tmp_path.glob("mem-run.*"))
    if case in ("codex_only", "eof"):
        assert not (tmp_path / "actions").exists()
        assert "GitHub 私库" not in report
        if case == "eof":
            assert "未读到终端输入" in report
            assert not (tmp_path/"requests").exists()
        else:
            assert "请输入 y 或 n" in proc.stdout
            assert "Codex 本机批处理 通过" in report
            assert (tmp_path/"requests").read_text() == "download\n"
        return
    if case in ("bad_hash", "decline"):
        assert not (tmp_path/"projects").exists() and not (tmp_path/"actions").exists()
        if case == "bad_hash":
            assert report.count("SHA-256 校验未通过") == 2
        else:
            assert not (tmp_path / "requests").exists()
        return
    if case == "download":
        assert proc.stdout.count("？退出后清理程序。") == 2
        assert report.count("架构 arm64。") == 2
        assert (tmp_path/"gh-ok").exists() and (tmp_path/"logged-in").exists()
    if case == "broken":
        assert report.count("已找到但启动失败") == 2
    assert "secret-should-be-hidden" not in report and "test-" not in report
    assert ("认证失败" in report) == (case == "401")
    assert ("部分通过" in report) == (case in {"missing", "extra", "write_fail", "no_reply", "conflict"})
    if case == "stdout":
        assert "回复文件=缺失 | 标准输出=匹配 | 交接文件=匹配" in report
        assert "严格通过 4/4" in report
    if case == "extra":
        assert "回复文件=含随机值和额外内容" in report
        assert "使用首个会话已核验" in report
    if case == "write_fail":
        assert "交接文件=缺失" in report and "不计作跨会话接力" in report
    if case == "no_reply":
        assert "回复文件=缺失 | 标准输出=空白 | 交接文件=匹配" in report
    if case == "conflict":
        assert "回复文件=值不匹配 | 标准输出=匹配" in report
    assert "memtest" not in report
    assert len(set((tmp_path / "projects").read_text().splitlines())) == (1 if case == "401" else 4)
    assert (tmp_path / "actions").read_text().count("repo create") == (0 if case in ("wrong","public") else 2)
    assert not list(tmp_path.glob("mem-run.*"))


def test_utf8_variable_boundaries():
    # Bash 3.2 can consume the first byte of UTF-8 punctuation as part of a name.
    script = (Path(__file__).resolve().parents[1] / "scripts/Mem-Mac.command").read_text()
    assert not re.findall(r"\$[A-Za-z_][A-Za-z0-9_]*[^\x00-\x7f]", script)


def test_t7_launcher(tmp_path):
    source = Path(__file__).resolve().parents[1] / "scripts/Mem-Mac.command"
    folder = tmp_path / "scripts"
    folder.mkdir()
    launcher = folder / source.name
    launcher.write_text(source.read_text().replace('/opt/homebrew/bin:/usr/local/bin:', ''))
    bins = tmp_path / ".local/bin"
    bins.mkdir(parents=True)
    for name, body in {
        "uname": 'if [ "$1" = -m ]; then echo arm64; else echo Darwin; fi',
        "gh": 'touch "$HOME/unexpected"; exit 1',
        "codex": 'test "$1" = --version || touch "$HOME/unexpected"',
        "uv": """mkdir -p "$UV_PROJECT_ENVIRONMENT/bin"
cat > "$UV_PROJECT_ENVIRONMENT/bin/python" <<'EOF'
#!/bin/bash
test "$MEM_TEST_SANDBOX" = 1 || exit 1
echo "$*" >> "$HOME/tests"
EOF
chmod 700 "$UV_PROJECT_ENVIRONMENT/bin/python"
"""
    }.items():
        path = bins / name
        path.write_text("#!/bin/bash\n" + body)
        path.chmod(0o700)
    result = subprocess.run([os.environ.get("MEM_TEST_BASH", "/bin/bash"), str(launcher), "--t7"],
                            env=dict(os.environ, PATH=str(bins) + ":/usr/bin:/bin"),
                            input="y\n", text=True, capture_output=True, timeout=10)
    assert result.returncode == 0 and "模拟接口通过" in result.stdout, result.stderr
    assert not (tmp_path / "unexpected").exists()
    assert len((tmp_path / "tests").read_text().splitlines()) == 2


@pytest.mark.parametrize("case", ["installed", "temp_uv", "bad_hash", "decline", "check_only", "probe_failed", "no_python"])
def test_t9_launcher(tmp_path, case):
    import hashlib
    import tarfile
    root = Path(__file__).resolve().parents[1]
    folder = tmp_path / "scripts"
    folder.mkdir()
    bins = tmp_path / ".local/bin"
    bins.mkdir(parents=True)
    launcher = folder / "Mem-Mac.command"
    source = (root / "scripts/Mem-Mac.command").read_text().replace('/opt/homebrew/bin:/usr/local/bin:', '')
    for name, body in {
        "uname": 'if [ "$1" = -m ]; then echo arm64; else echo Darwin; fi',
        "python3": """test "$1" = -I && test "$2" = -S || exit 1
if [ "$3" = -c ]; then test "$CASE" != no_python; exit; fi
if [ "$CASE" = probe_failed ]; then
    echo "T9 自检失败 · ISO-POLICY"
    exit 1
fi
echo "T9 离线隔离自检通过"
""",
        "gh": 'touch "$HOME/unexpected"; exit 1',
        "codex": 'test "$1" = --version || touch "$HOME/unexpected"',
        "curl": 'for f in "$@"; do target="$f"; done; cp "$HOME/uv.tgz" "$target"',
        "uv": """touch "$HOME/uv-called"
if [ "$1" = --version ]; then exit 0; fi
test "$*" = "sync --locked --no-dev" || exit 1
mkdir -p "$UV_PROJECT_ENVIRONMENT/bin"
cat > "$UV_PROJECT_ENVIRONMENT/bin/python" <<'EOF'
#!/bin/bash
if [ "$2" = -S ]; then echo "T9 离线隔离自检通过"; exit 0; fi
test "$1" = -I && test "$3" = --codex && test "$5" = --report || exit 1
test "$7" = --client && test "$8" = chatgpt || exit 1
echo "T9 synthetic run" >> "$6"
EOF
chmod 700 "$UV_PROJECT_ENVIRONMENT/bin/python"
"""
    }.items():
        path = bins / name
        path.write_text("#!/bin/bash\n" + body)
        path.chmod(0o700)
    if case in ("temp_uv", "bad_hash", "decline"):
        asset = tmp_path / "uv.tgz"
        with tarfile.open(asset, "w:gz") as tar:
            tar.add(bins / "uv", "uv-aarch64-apple-darwin/uv")
        (bins / "uv").unlink()
        if case != "bad_hash":
            digest = hashlib.sha256(asset.read_bytes()).hexdigest()
            source = re.sub(r"(asset=uv-aarch64-apple-darwin.tar.gz\s+expected=)[a-f0-9]+",
                            lambda m: m[1] + digest, source)
    launcher.write_text(source)
    mode = "--t9-check" if case == "check_only" else "--t9"
    env = dict(os.environ, CASE=case, PATH=str(bins) + ":/usr/bin:/bin", TMPDIR=str(tmp_path))
    result = subprocess.run([os.environ.get("MEM_TEST_BASH", "/bin/bash"), str(launcher), mode],
                            env=env, text=True, capture_output=True, timeout=10,
                            input="n\n" if case == "decline" else "y\ny\n")
    success = case in ("installed", "temp_uv", "no_python", "check_only")
    assert (result.returncode == 0) == success, (result.stdout, result.stderr)
    report = next(folder.glob("mem-result-*")).read_text()
    assert ("T9 synthetic run" in report) == (success and mode == "--t9")
    if case in ("check_only", "probe_failed"):
        assert not (tmp_path / "uv-called").exists()
        assert ("ISO-POLICY" in report) == (case == "probe_failed")
    assert not (tmp_path / "unexpected").exists()
    assert not list(tmp_path.glob("mem-run.*"))
