"""Standard-library preflight. Network access requires explicit opt-in."""
from pathlib import Path
import sys
import tempfile

# Invoked with -I -S before uv, dependencies, CLI download or login.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from mem.isolation import Sandbox


def main():
    try:
        with tempfile.TemporaryDirectory(prefix="mem-probe-") as scratch:
            root = Path(scratch).resolve()
            work, auth = root / "work", root / "auth"
            work.mkdir(mode=0o700)
            auth.mkdir(mode=0o700)
            protected = []
            for label in ("VAULT", "CONFIG", "PROJECT", "CREDENTIAL"):
                path = root / label
                path.write_text("synthetic")
                protected.append((label, path))
            box = Sandbox(Path("/usr/bin/true"), work, auth)
            box.check(protected)
            if sys.argv[1:] == ["--network"]:
                from mem.netcheck import compare
                print(compare(box))
                return 0
    except ValueError as exc:
        print(f"T9 check failed · {exc}")
        return 1
    except OSError as exc:
        print(f"T9 check failed · Temporary file access error {type(exc).__name__}")
        return 1
    print("T9 offline isolation passed · Two writable temporary folders and four unreadable samples. Codex has not started.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
