from typer.testing import CliRunner
from mem.cli import app
from mem.config import git


def test_pipeline(setup):
    v, remote, p = setup
    cli = CliRunner()
    assert cli.invoke(app, ["sync", "--bootstrap"]).exit_code == 0
    before = git(remote, "rev-parse", "main:profile.md").stdout
    r = cli.invoke(app, ["handoff", "--manual"], input="Tests done\nReview\nLocal checks\nContinue\n")
    assert r.exit_code == 0, r.output
    text = cli.invoke(app, ["context", "--budget", "500"]).output
    assert "Tests done" in text and "Facts (auto)" in text and "unverified" in text
    assert "Tests done" not in cli.invoke(app, ["context", "--profile"]).output
    assert git(remote, "rev-parse", "main:profile.md").stdout == before
    assert not git(p, "status", "--porcelain").stdout
