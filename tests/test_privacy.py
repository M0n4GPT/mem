from pathlib import Path
import subprocess
import sys

from mem.config import git

CHECK = Path(__file__).resolve().parents[1] / "scripts/check_privacy.py"


def test_index_privacy(tmp_path):
    git(tmp_path, "init", "-q")
    folder = tmp_path / "nested folder"
    folder.mkdir()
    allowed = folder / "notes.md"
    allowed.write_bytes(b"x" * 1_000_000)
    git(tmp_path, "add", "--", str(allowed))
    subprocess.run([sys.executable, "-I", CHECK], check=True)
    names = ["sample.ZIP", "sessions.jsonl", "conversations-2.json",
             "auth.json", ".env.local", "history.sqlite3", "chat.html"]
    for name in names:
        (folder / name).write_text("synthetic")
    (folder / "big.bin").write_bytes(b"x" * 1_000_001)
    secret = "ghp_" + "z" * 36
    allowed.write_text(secret)
    git(tmp_path, "add", "-f", "--", str(folder))
    allowed.write_text("safe working copy")
    result = subprocess.run([sys.executable, "-I", CHECK], capture_output=True, text=True)
    assert result.returncode == 1
    assert result.stderr.count("blocked file name") == len(names)
    assert "exceeds 1 MB" in result.stderr and "Possible credential github" in result.stderr
    assert secret not in result.stdout + result.stderr
