"""Public distribution defaults and migration checks."""
from types import SimpleNamespace

import pytest

from mem import catalog, history, history_review, review


@pytest.mark.parametrize("url", [
    "https://github.com/example/mem.git",
    "https://github.com.example.org/example/agent-memory.git",
    "https://github.com/example/agent-memory.git/extra",
    "https://github.com/../agent-memory.git",
    "git@github.com:example/agent-memory.git", None,
])
def test_block_unexpected_destinations(setup, monkeypatch, url):
    monkeypatch.setattr(review, "destination", lambda root: url)
    with pytest.raises(ValueError, match="HTTPS"):
        history_review.origin()


@pytest.mark.parametrize("login,repo,success", [
    ("example", "example/agent-memory", True),
    ("another", "example/agent-memory", False),
    ("example", "another/agent-memory", False),
    ("example", "", False),
])
def test_require_verified_owner(setup, monkeypatch, login, repo, success):
    url = "https://github.com/example/agent-memory.git"
    monkeypatch.setattr(review, "destination", lambda root: url)

    def fake(args, **kwargs):
        assert args[1:4] == ["api", "--hostname", "github.com"]
        if args[4] == "user":
            return SimpleNamespace(returncode=0, stdout=login)
        assert args[4] == "repos/example/agent-memory"
        assert all(term in args[-1] for term in (".private", ".permissions.push", ".default_branch"))
        return SimpleNamespace(returncode=0, stdout=repo)

    monkeypatch.setattr(history_review.subprocess, "run", fake)
    if success:
        history_review.verify_private()
    else:
        with pytest.raises(ValueError, match="privacy"):
            history_review.verify_private()


def test_old_preferences():
    old = "# ChatGPT · 个人偏好候选\n- 语言 | 中文 | 2025-01-01 | 2026-01-01\n"
    new = history.render(history.parse(old))
    assert "Language | Chinese" in new
    assert history.parse(new) == history.parse(old)


def test_old_labels():
    old = {"id": 1, "kind": "提问", "categories": ["兴趣"], "topic": "Pottery"}
    labels = catalog.validate({"items": [old]}, [SimpleNamespace(role="user")])
    assert labels == [dict(old, kind="Question", categories=["Interest"])]
