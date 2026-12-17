"""Simulate Codex sessions in independent temporary Git repositories."""
import os
from pathlib import Path
import subprocess

import pytest


CLI = r"""
case "$1" in
  --version) echo codex-cli 0.178.0; exit 0 ;;
  login) exit 0 ;;
  -s) printf '%s\n' "$4" | awk '/^## Next step$/ {getline; print}' > "$HOME/manual-id"; exit 0 ;;
  exec) shift ;;
  *) exit 25 ;;
esac
echo "${PWD##*/}" >> "$HOME/calls"
while [ "$#" -gt 1 ]; do
  case "$1" in
    --ephemeral) shift ;;
    --json) events=yes; shift ;;
    -s) sandbox=$2; shift 2 ;;
    -o) output=$2; shift 2 ;;
    *) exit 20 ;;
  esac
done
case "${PWD##*/}" in
  A)
    [[ "$sandbox" = read-only ]] || exit 21
    if [[ "$CASE" = auth ]]; then exit 1; fi
    if [[ "$CASE" = wrong_a ]]; then echo wrong > "$output"; exit 0; fi
    printf '%s\n' "$1" | awk '/Completed ID:/ {a=$3} /Next ID:/ {print a,$3}' > "$output"
    ;;
  B)
    [[ "$sandbox" = read-only ]] || exit 22
    printf '%s\n' "$1" > "$HOME/received"
    if [[ "$CASE" = wrong_b ]]; then echo wrong > "$output"; exit 0; fi
    printf '%s\n' "$1" | awk '/^## Next step$/ {getline; print}' > "$output"
    ;;
  C)
    [[ "$sandbox" = workspace-write && "$events" = yes ]] || exit 23
    [[ "$1" != *"$(cat probe.txt)"* ]] || exit 24
    if [[ "$CASE" = no_tools ]]; then echo NO_TOOL > "$output"; exit 0; fi
    echo '{"type":"item.started","item":{"type":"command_execution","command":"private-log"}}'
    if [[ "$CASE" = blocked ]]; then
      echo '{"type":"item.completed","item":{"type":"command_execution","exit_code":1}}'
      echo BLOCKED > "$output"
      exit 0
    fi
    cp probe.txt .mem/outbox/handoff.md
    cp probe.txt "$output"
    echo '{"type":"item.completed","item":{"type":"command_execution","exit_code":0}}'
    ;;
esac
"""


@pytest.mark.parametrize("case", ["ok", "auth", "wrong_a", "wrong_b", "no_tools", "blocked", "interactive"])
def test_relay(tmp_path, case):
    source = Path(__file__).resolve().parents[1] / "scripts/Mem-Mac.command"
    script = tmp_path / "Mem-Codex-Relay.command"
    script.write_text(source.read_text().replace('/opt/homebrew/bin:/usr/local/bin:', ''))
    bins = tmp_path / ".local/bin"
    bins.mkdir(parents=True)
    for name, body in {
        "uname": 'if [[ "$1" == -m ]]; then echo arm64; else echo Darwin; fi',
        "uuidgen": 'echo "sample-$$-$RANDOM"',
        "sleep": 'exec /bin/sleep 0.05',
        "codex": CLI,
        "gh": 'touch "$HOME/unexpected"; exit 1',
    }.items():
        exe = bins / name
        exe.write_text("#!/bin/bash\n" + body)
        exe.chmod(0o700)
    env = dict(os.environ, CASE=case, TMPDIR=str(tmp_path), PATH=str(bins)+":/usr/bin:/bin")
    command = [os.getenv("MEM_TEST_BASH", "bash"), str(script)]
    if case == "interactive":
        import pty
        import time
        master, slave = pty.openpty()
        try:
            with subprocess.Popen(command, env=env, stdin=slave, stdout=slave,
                                  stderr=subprocess.PIPE) as result:
                os.write(master, b"y\n")
                source_id = tmp_path / "manual-id"
                deadline = time.monotonic() + 12
                while not source_id.exists() and time.monotonic() < deadline and result.poll() is None:
                    time.sleep(0.05)
                if source_id.exists():
                    os.write(master, source_id.read_bytes())
                try:
                    result.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    result.kill()
                    raise
        finally:
            os.close(master)
            os.close(slave)
    else:
        result = subprocess.run(command, env=env, input="", text=True, capture_output=True, timeout=20)
    report = next(tmp_path.glob("mem-result-*")).read_text()
    assert "memsample" not in report and "private-log" not in report
    assert not (tmp_path / "unexpected").exists()
    assert not list(tmp_path.glob("mem-run.*"))
    passed = case in ("ok", "no_tools", "blocked", "interactive")
    assert (result.returncode == 0) == passed, (report, result.stderr)
    assert ("启动器批处理接力=通过" in report) == passed
    assert ("直接文件操作=通过" in report) == (case in ("ok", "wrong_a", "wrong_b", "interactive"))
    expected = {"auth": ["A"], "wrong_a": ["A", "C"]}.get(case, ["A", "B", "C"])
    assert (tmp_path / "calls").read_text().splitlines() == expected
    if "B" in expected:
        assert "## Next step\nmemsample" in (tmp_path / "received").read_text()
    if case == "interactive":
        assert "交互首条提示=人工核对通过" in report
    if case == "no_tools":
        assert "命令启动=0" in report and "模型自报无工具" in report
    if case == "blocked":
        assert "非零或未知=1" in report and "直接写回=缺失" in report
