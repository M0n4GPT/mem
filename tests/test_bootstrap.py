from pathlib import Path
import os
import subprocess
import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/create-private-repos.sh"


@pytest.mark.parametrize("case", ["ok", "wrong", "public"])
def test_mac_script_stub(tmp_path, case):
    stub = tmp_path / "gh"
    stub.write_text("""#!/bin/bash
echo "$*" >> calls
if [[ "$2" == user ]]; then
  if [[ "$CASE" == wrong ]]; then echo wrong; else echo M0n4GPT; fi
elif [[ "$1" == repo ]]; then
  [[ "$3" == M0n4GPT/* && "$4" == --private ]] || exit 2
  touch "${3#*/}"
elif [[ "$3" == --silent ]]; then
  [[ -f "${2##*/}" || "$CASE" == public ]]
elif [[ "$CASE" == public ]]; then
  echo 'NOT PRIVATE'
else
  echo "${2#repos/}"
fi
""")
    stub.chmod(0o700)
    env = dict(os.environ, CASE=case, PATH=str(tmp_path)+os.pathsep+os.environ["PATH"])
    result = subprocess.run(["bash", str(SCRIPT)], env=env)
    assert (result.returncode == 0) == (case == "ok")
    calls = (tmp_path/"calls").read_text()
    assert calls.count("repo create") == (2 if case == "ok" else 0)
