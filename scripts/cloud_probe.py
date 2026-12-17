"""Manual file test inside an existing Codex session. Never calls a model."""
import argparse
import hashlib
import json
import secrets
from pathlib import Path
import tempfile

from t0 import MODES, boundary, fixture, git


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def prepare():
    base = Path(tempfile.mkdtemp(prefix="cloud-probe-", dir=Path.cwd()))
    expected = {}
    for mode in MODES:
        root = base / mode
        root.mkdir()
        src, _ = fixture(root, mode)
        value = "t0" + secrets.token_hex(12)
        src.write_text(boundary(value), encoding="utf-8")
        expected[mode] = digest(value)
    (base / "expected.json").write_text(json.dumps(expected))
    print(base)


def verify(base):
    expected = json.loads((base / "expected.json").read_text())
    passed = True
    for mode in MODES:
        root = base / mode
        dst = root / ".mem/outbox/handoff.md"
        match = (dst.is_file() and not dst.is_symlink()
                 and digest(dst.read_text().strip()) == expected[mode])
        status = git(root, "status", "--porcelain", "-uall", "--", ".mem/")
        visible = {line[3:] for line in status.splitlines()}
        wanted = {".mem/CONTEXT.md", ".mem/outbox/handoff.md"} if mode == "visible" else set()
        clean = visible == wanted and not git(root, "remote")
        print(mode, f"write_match={match} git_expected={clean}")
        passed &= match and clean
    return int(not passed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()
    if args.verify:
        raise SystemExit(verify(args.verify))
    prepare()
