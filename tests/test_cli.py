from typer.testing import CliRunner
from mem.cli import app
from mem.config import git


def test_pipeline(setup):
    v, remote, p = setup
    cli = CliRunner()
    assert cli.invoke(app, ["sync", "--bootstrap"]).exit_code == 0
    before = git(remote, "rev-parse", "main:profile.md").stdout
    r = cli.invoke(app, ["handoff", "--manual"], input="完成测试\n复核\n本地验证\n继续推进\n")
    assert r.exit_code == 0, r.output
    text = cli.invoke(app, ["context", "--budget", "500"]).output
    assert "完成测试" in text and "Facts (auto)" in text and "unverified" in text
    assert "完成测试" not in cli.invoke(app, ["context", "--profile"]).output
    assert git(remote, "rev-parse", "main:profile.md").stdout == before
    assert not git(p, "status", "--porcelain").stdout
