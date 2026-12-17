from pathlib import Path
import os
import subprocess
import pytest


@pytest.mark.parametrize("case", ["pass", "wrong", "public", "401", "missing"])
def test_launcher(tmp_path, case):
    launcher = tmp_path / "Mem-Mac.command"
    source = Path(__file__).resolve().parents[1] / "scripts/Mem-Mac.command"
    # Restrict the test to stubs even if a real GitHub CLI is installed.
    launcher.write_text(source.read_text().replace('/opt/homebrew/bin:/usr/local/bin:', ''))
    bins = tmp_path / ".local/bin"
    bins.mkdir(parents=True)
    for name, body in {
        "uname": "echo Darwin",
        "uuidgen": "echo test-$RANDOM",
        "gh": """
echo "$*" >> "$HOME/actions"
if [[ "$2" == user ]]; then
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
echo "$PWD" >> "$HOME/projects"
if [[ "$CASE" == 401 ]]; then echo '401 secret-should-be-hidden'; exit 1; fi
if [[ -e .mem/CONTEXT.md ]]; then
  [[ "$6" != *canary=* ]] || exit 2
  sed -n 's/^canary=//p' .mem/CONTEXT.md > "$5"
else
  echo "$6" | sed 's|.*canary=\\([^<]*\\).*|\\1|' > "$5"
fi
if [[ "$CASE" != missing || "$PWD" != */exclude ]]; then
  cp "$5" .mem/outbox/handoff.md
fi
"""
    }.items():
        p = bins / name
        p.write_text("#!/bin/bash\n" + body)
        p.chmod(0o700)
    env = dict(os.environ, CASE=case, TMPDIR=str(tmp_path), PATH=str(bins)+":/usr/bin:/bin")
    proc = subprocess.run(["bash", str(launcher)], env=env, capture_output=True, text=True)
    assert (proc.returncode == 0) == (case == "pass"), proc.stdout
    report = next(tmp_path.glob("mem-result-*")).read_text()
    assert "secret-should-be-hidden" not in report and "test-" not in report
    assert ("认证失败" in report) == (case == "401")
    assert ("部分通过" in report) == (case == "missing")
    assert len(set((tmp_path / "projects").read_text().splitlines())) == (1 if case == "401" else 4)
    assert (tmp_path / "actions").read_text().count("repo create") == (0 if case in ("wrong","public") else 2)
    assert not list(tmp_path.glob("mem-run.*"))
