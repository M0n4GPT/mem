"""Inspect staged Git blobs, including files hidden by ignore rules."""
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from mem.scan import scan

MAX_BYTES = 1_000_000
BLOCKED = ("*.zip", "*.jsonl", "conversations*.json", "auth.json", ".env*",
           "*.sqlite*", "*.db", "chat.html", "*.log", "mem-result-*")


def git(*args):
    return subprocess.check_output(["git", *args])


def violation(path, oid):
    name = PurePosixPath(path).name.casefold()
    if any(fnmatchcase(name, pattern) for pattern in BLOCKED):
        return "blocked file name"
    if int(git("cat-file", "-s", oid)) > MAX_BYTES:
        return "file exceeds 1 MB"
    data = git("cat-file", "blob", oid)
    try:
        scan(data.decode("utf-8", errors="replace"))
    except ValueError as error:
        return str(error)
    return None


def main():
    failures = 0
    entries = git("ls-files", "--stage", "-z").split(b"\0")
    for entry in entries:
        if not entry:
            continue
        metadata, raw_path = entry.split(b"\t", 1)
        mode, oid, stage = metadata.decode("ascii").split()
        path = raw_path.decode("utf-8", errors="replace")
        if stage != "0" or mode not in ("100644", "100755"):
            reason = "expected a regular tracked file"
        else:
            reason = violation(path, oid)
        if reason:
            failures += 1
            print(f"Blocked blob {oid[:12]} ({reason})", file=sys.stderr)
    if failures:
        print(f"{failures} privacy violations. Inspect staged files locally.", file=sys.stderr)
        return 1
    print(f"Privacy check passed for {len(entries) - 1} tracked files.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
