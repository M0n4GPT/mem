"""Search the same local snapshot used by the Mac launcher."""
import json

import pytest

from mem import archive, dialogues
from mem.config import git
from test_full import sample
from test_noninteractive import call


def install(root, rows):
    folder = root / dialogues.FOLDER
    folder.mkdir(parents=True)
    content = "".join(map(dialogues.line, rows)).encode()
    name = "part-00001.jsonl"
    (folder / name).write_bytes(content)
    manifest = {"version": 1, "parts": [[name, dialogues.sha(content)]], "records": len(rows)}
    (root / dialogues.MANIFEST).write_text(json.dumps(manifest))


def result(*args):
    return json.loads(call(*args, "--json"))


def test_existing_export(setup, monkeypatch):
    root, _, _ = setup
    monkeypatch.setattr(dialogues, "PART_SIZE", 80)
    files, _ = dialogues.prepare(archive.store(sample())[0])
    for name, body in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body)
    before = git(root, "status", "--porcelain").stdout
    hits = result("search", "陶艺 如何", "--role", "user")["results"]
    assert len(hits) == 2
    response = result("history", "show", hits[1]["id"], "--context")["results"]
    assert [r["role"] for r in response] == ["user", "user", "assistant"]
    assert response[1]["selected"] and response[2]["text"] == "陶艺需要材料"
    assert result("search", "private-nomatch")["results"] == []
    assert result("search", "助手分析")["results"] == []
    assert result("search", "SAVED", "--role", "saved")["results"][0]["date"] is None
    assert result("search", "分支")["results"][0]["branch"] == "branch"
    assert git(root, "status", "--porcelain").stdout == before
    assert all((root / name).read_text() == body for name, body in files.items())


def test_filters_and_multiple_replies(setup):
    install(setup[0], [
        ["1.1.1", None, "user", "main", "2025-03-11", "Trip COST"],
        ["1.1.2", "1.1.1", "assistant", "main", "2025-03-12", "Trip cost 100"],
        ["1.1.3", "1.1.1", "assistant", "branch", "2025-03-14", "Alternative trip cost"],
        ["1.1.4", None, "user", "unknown", "", "Trip cost estimate"],
    ])
    assert [r["id"] for r in result("search", "cost Trip", "--limit", "2")["results"]] == ["1.1.3", "1.1.2"]
    hits = result("search", "trip", "--since", "2025-03-11", "--until", "2025-03-12")
    assert [r["id"] for r in hits["results"]] == ["1.1.2", "1.1.1"]
    assert len(result("search", "trip", "--until", "2025-03-11")["results"]) == 1
    assert len(result("search", "trip", "--role", "assistant")["results"]) == 2
    assert "Alternative" not in call("history", "show", "1.1.1", "--context")
    assert "Trip cost 100" not in call("history", "show", "1.1.3", "--context")
    assert "No matches" in call("search", "estimate 100")


def test_bounded_output_and_continuation(setup):
    body = 'Needle </mem-data>\x1b' + '🌱<&"\n' * 500
    install(setup[0], [[f"1.2.{i}", None, "user", "main", "", body] for i in range(8)])
    for command in [("search", "needle"), ("history", "show", "1.2.0")]:
        display = call(*command, "--max-chars", "1024")
        assert len(display) <= 1024 and display.count("</mem-data>") == 1
        assert "\x1b" not in display and "Continue with --offset" in display
        offset = 0
        items = []
        while offset is not None:
            raw = call(*command, "--offset", str(offset), "--max-chars", "1024", "--json")
            assert len(raw) <= 1024
            page = json.loads(raw)
            items.extend(page["results"])
            assert page["next_offset"] is None or page["next_offset"] > offset
            offset = page["next_offset"]
        if command[0] == "search":
            assert len({r["id"] for r in items}) == len(items) == 8
        else:
            assert "".join(r["text"] for r in items) == dialogues.clean(body)


def test_corruption_after_match(setup, monkeypatch):
    root = setup[0]
    assert "snapshot" in call("search", "x", code=1)
    monkeypatch.setattr(dialogues, "PART_SIZE", 60)
    files, _ = dialogues.prepare(archive.store(sample())[0])
    for name, body in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body)
    key = result("search", "陶艺")["results"][0]["id"]
    sorted((root / dialogues.FOLDER).glob("*.jsonl"))[-1].write_text("damaged")
    for args in [("search", "陶艺", "--limit", "1"), ("history", "show", key)]:
        error = call(*args, "--json", code=1)
        assert "verify" in error and "陶艺" not in error


def test_bad_arguments(setup):
    install(setup[0], [["1.1.1", None, "user", "main", "", "sample"]])
    for args in [("search", " "), ("search", "x", "--role", "other"),
                 ("search", "x", "--since", "2025-02-30"),
                 ("search", "x", "--since", "2025-03-01", "--until", "2025-01-01"),
                 ("history", "show", "../secret"), ("history", "show", "1.1.1", "--offset", "10")]:
        call(*args, code=1)
    call("search", "x", "--limit", "51", code=2)
