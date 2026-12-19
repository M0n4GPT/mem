from pathlib import Path
import os
import re
import subprocess
import pytest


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
    echo "T9 check failed · ISO-POLICY"
    exit 1
fi
echo "T9 offline isolation passed"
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
if [ "$2" = -S ]; then echo "T9 offline isolation passed"; exit 0; fi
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
