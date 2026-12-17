import os
import pytest
from mem.config import git, init, link


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for key in list(os.environ):
        if key.startswith("GIT_"):
            monkeypatch.delenv(key)
    for k, v in dict(HOME=str(tmp_path), GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file",
                     GIT_AUTHOR_NAME="test", GIT_AUTHOR_EMAIL="test@localhost",
                     GIT_COMMITTER_NAME="test", GIT_COMMITTER_EMAIL="test@localhost").items():
        monkeypatch.setenv(k, v)


@pytest.fixture
def setup(tmp_path, monkeypatch):
    remote, repo, project = [tmp_path / n for n in ("remote.git", "vault", "project")]
    git(tmp_path, "init", "--bare", "-b", "main", str(remote))
    init(repo, str(remote))
    git(tmp_path, "init", "-b", "main", str(project))
    monkeypatch.chdir(project)
    link("alpha")
    return repo, remote, project
