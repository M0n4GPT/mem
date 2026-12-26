"""Smoke-test the public entry points without a network or an existing vault."""
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def test_local_markdown_links():
    for page in [*ROOT.glob("*.md"), *(ROOT / "docs").rglob("*.md"), *(ROOT / "skills").rglob("*.md")]:
        prose = re.sub(r"```.*?```", "", page.read_text(), flags=re.S)
        for link in re.findall(r"\]\(([^)]+)\)", prose):
            if link.startswith("https://"):
                continue
            path, _, anchor = link.partition("#")
            target = (page.parent / path).resolve() if path else page
            assert target.is_relative_to(ROOT) and target.is_file(), (page, link)
            if anchor:
                headings = re.findall(r"^#+ (.+)$", target.read_text(), re.M)
                assert anchor in [
                    re.sub(r"[^\w -]", "", title.lower()).replace(" ", "-")
                    for title in headings
                ], (page, link)


def test_pipx_uses_github_release_wheel():
    # The name "mem" on PyPI belongs to a different project.
    commands = [re.findall(r"^pipx install (.+)$", (ROOT / path).read_text(), re.M)
                for path in ("README.md", "docs/install.md")]
    assert commands[0] == commands[1] and len(commands[0]) == 1
    assert re.fullmatch(
        r"https://github\.com/M0n4GPT/mem/releases/download/v(\d+\.\d+\.\d+)/mem-\1-py3-none-any\.whl",
        commands[0][0],
    )


def test_readme_demo(tmp_path):
    readme = (ROOT / "README.md").read_text()
    demo = next(block for block in re.findall(r"```sh\n(.*?)```", readme, re.S)
                if "mem handoff --manual" in block)
    env = dict(os.environ, TMPDIR=str(tmp_path),
               PATH=str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"])
    result = subprocess.run(["/bin/bash", "-c", demo], env=env, text=True,
                            capture_output=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert "Saved locally. No origin configured" in result.stdout
    assert "## Decisions (with reasons)\nUse UTC to avoid date shifts." in result.stdout
    assert "## Next step\nTest February 29." in result.stdout
    assert "truncated no" in result.stderr
    assert not (tmp_path / ".config/mem/config.toml").exists()
