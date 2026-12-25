"""Parse documented Mem examples offline. Never dispatch a documented command."""
from pathlib import Path
import re
import shlex

import frontmatter
import pytest
from typer.main import get_command
import yaml

from mem.cli import app
from mem.config import git
from typer.testing import CliRunner

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"


def examples(markdown):
    # Accept inline code and shell snippets, including pipelines and redirection.
    fence = None
    for line in markdown.replace("\\\n", " ").splitlines():
        if line.lstrip().startswith("```"):
            fence = line.strip()[3:].strip() if fence is None else None
            continue
        if fence not in (None, "", "sh", "bash", "zsh", "shell", "console"):
            continue
        for code in [line] if fence is not None else re.findall(r"`([^`]+)`", line):
            lex = shlex.shlex(code, posix=True, punctuation_chars="|&;<>")
            lex.whitespace_split = True
            words = list(lex)
            for i, word in enumerate(words):
                if Path(word).name != "mem":
                    continue
                if i and words[i-1] not in ("|", "||", "&&", ";", "$", "run", "command") and "=" not in words[i-1]:
                    continue
                args = []
                for arg in words[i+1:]:
                    if re.fullmatch(r"[|&;<>]+", arg):
                        break
                    args.append(arg)
                yield args, fence is None


def validate(root, args, inline):
    command = root
    rest = list(args)
    while rest and not rest[0].startswith("-") and hasattr(command, "commands"):
        name = rest.pop(0)
        assert name in command.commands, f"Unknown subcommand {name}"
        command = command.commands[name]
    # Inline names such as `mem init` are references, not invocations.
    if inline and not rest:
        return
    if rest == ["--help"]:
        assert "--help" in command.get_help_option_names(command.context_class(command))
        return
    assert not hasattr(command, "commands"), "Missing subcommand"
    with command.make_context(command.name, rest):
        pass


def test_documented_cli():
    root = get_command(app)
    pages = [*ROOT.glob("*.md"), *(ROOT / "docs").rglob("*.md"), *SKILLS.rglob("*.md")]
    for page in pages:
        for args, inline in examples(page.read_text()):
            try:
                validate(root, args, inline)
            except Exception as exc:
                pytest.fail(f"{page.relative_to(ROOT)}: mem {args!r}: {exc}")


def test_cli_examples_reject_drift():
    root = get_command(app)
    snippet = '`mem history missing`\n```sh\necho ok | mem context --typo > out\n```'
    assert list(examples(snippet)) == [(["history", "missing"], True), (["context", "--typo"], False)]
    for cmd, error in [("history missing", "Unknown subcommand"), ("context --typo", "No such option"),
                       ("import reply.md", "Missing parameter")]:
        with pytest.raises(Exception, match=error):
            validate(root, cmd.split(), False)


@pytest.mark.parametrize("name", ["mem-load", "mem-save"])
def test_manual_skill(name):
    folder = SKILLS / name
    skill = frontmatter.load(folder / "SKILL.md")
    assert skill["name"] == name and skill["description"].strip()
    assert skill["disable-model-invocation"] is True
    settings = yaml.safe_load((folder / "agents/openai.yaml").read_text())
    assert settings["policy"]["allow_implicit_invocation"] is False
    commands = [args[0] for args, _ in examples(skill.content) if args]
    assert commands == (["context"] if name == "mem-load" else ["import"])


def test_skill_handoff_round_trip(setup, tmp_path):
    root, _, _ = setup
    git(root, "remote", "remove", "origin")
    cli = CliRunner()
    skill = frontmatter.load(SKILLS / "mem-save/SKILL.md")
    draft = re.search(r"```markdown\n(.*?)```", skill.content, re.S)[1]
    draft = draft.replace("# mem-handoff demo", "# mem-handoff alpha")
    path = tmp_path / "private draft.md"
    path.write_text(draft)
    result = cli.invoke(app, ["import", str(path), "--author", "codex"])
    assert result.exit_code == 0 and "No origin configured" in result.stdout
    loaded = cli.invoke(app, ["context", "--project", "alpha", "--stats"])
    assert loaded.exit_code == 0
    assert "Add a month-end test." in loaded.stdout and "unverified" in loaded.stdout
    assert "Budget" in loaded.stderr
    assert len(list((root / "inbox").glob("*.md"))) == 1
    assert not (root / "projects/alpha.md").exists()
