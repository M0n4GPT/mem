import pytest
from typer.testing import CliRunner
from mem.config import git, init, link, vault
from mem.cli import app


def test_cli(setup):
    v, remote, project = setup
    runner = CliRunner()
    assert runner.invoke(app, ["init", str(v), "--remote", str(remote)]).exit_code == 0
    assert vault() == v
    assert git(v, "remote", "get-url", "origin").stdout.strip() == str(remote)
    before = (project / ".git/info/exclude").read_bytes()
    assert runner.invoke(app, ["link", "alpha"]).exit_code == 0
    assert before == (project / ".git/info/exclude").read_bytes()
    assert not git(project, "status", "--porcelain").stdout
    for name in ("../bad", "beta", ""):
        with pytest.raises(ValueError):
            link(name)
    with pytest.raises(ValueError):
        init(v, "different")


def test_nonempty(tmp_path):
    (tmp_path / "keep").touch()
    with pytest.raises(ValueError):
        init(tmp_path)
    assert not (tmp_path / ".git").exists()
