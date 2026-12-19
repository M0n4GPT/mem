import pytest
from mem.config import git
from mem.facts import collect, compare
from mem.scan import scan


@pytest.mark.parametrize("token", ["ghp_"+"a"*36, "github_pat_"+"b"*40, "sk-proj-"+"X"*40,
    "AKIA"+"A"*16, "AIza"+"X"*35, "-----BEGIN OPENSSH " + "PRIVATE KEY-----",
    "password="+"z"*20, "Bearer "+"w"*24])
def test_redact(token):
    with pytest.raises(ValueError) as err:
        scan("info\n"+token)
    assert token not in str(err.value)
    assert "line 2" in str(err.value)


def test_collect(setup, tmp_path):
    _, _, p = setup
    assert collect(tmp_path)[0] is None
    assert collect(p)[0] is None
    for i in range(6):
        git(p, "commit", "--allow-empty", "-qm", f"entry{i}")
    (p / "note").write_text("confidential body")
    (p / ".mem/outbox/handoff.md").touch()
    old, branch, facts = collect(p)
    assert branch == "main" and "entry0" not in facts and "entry1" in facts
    assert "note" in facts and "body" not in facts and ".mem" not in facts
    git(p, "commit", "--allow-empty", "-qm", "new")
    assert "1 new commit" in compare(p, old)
    git(p, "switch", "--detach", "HEAD~2")
    assert collect(p)[1] == "detached HEAD"
    assert "moved back" in compare(p, old)
    git(p, "commit", "--allow-empty", "-qm", "fork")
    assert "Divergent" in compare(p, old)
