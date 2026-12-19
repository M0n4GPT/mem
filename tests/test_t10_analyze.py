from contextlib import closing
from datetime import timedelta
import hashlib
import os
from pathlib import Path
import sqlite3
import subprocess

import pytest

import t10_analyze as diagnostic
from mem import history
from test_history import TODAY, build, chat


@pytest.mark.parametrize("texts,expected", [
    ([chat("以后用中文回复", "以后用英文回复")], "same_day"),
    ([chat("不要再用中文回答")], "withdrawn"),
    ([chat("请用英文回答"), chat("以后用中文回答", date_=TODAY-timedelta(days=10))], "weak_switch"),
    ([chat("请用英文回答"), chat("以后用中文回答", date_=TODAY-timedelta(days=400))], "stale_switch"),
])
def test_conflict_reason(texts, expected):
    build(texts)
    with closing(history.read_db()) as db:
        original = history.snapshot(db, TODAY)
        stats, reasons, examples = diagnostic.analyze(db,TODAY)
        assert history.snapshot(db,TODAY) == original
        assert stats[expected] == stats["conflicts"] == 1
        assert not examples and list(reasons) == ["语言"]
        assert sum(stats[s] for s in diagnostic.REASONS) == 1
        with pytest.raises(sqlite3.OperationalError):
            db.execute("DELETE FROM evidence")


def test_repeated_signal_does_not_count_as_many_notes():
    build([chat("请用英文回答",ident=str(i)) for i in range(12)] +
          [chat("请用中文回答",ident="other")])
    with closing(history.read_db()) as db:
        stats, _, _ = diagnostic.analyze(db,TODAY)
        assert stats["signals"] == 13 and stats["user_unique"] == 2
        assert stats["same_day"] == 1 and stats["active"] == 0 and stats["topics"] == 1


def test_cues_and_age():
    a = chat("我主要使用 macOS。\n我喜欢跑步。"+"Background"*50,
             "请翻译。以后用简体中文回答。","我习惯用这个吗？","我不再用旧版。",
             "如果你同意。我的目标是学习。","我计划旅行。")
    branch = chat("我喜欢备选分支")
    branch["current_node"] = "missing"
    build([a, branch, chat("我正在学习雕刻",date_=TODAY-timedelta(days=365))])
    with closing(history.read_db()) as db:
        stats, _, examples = diagnostic.analyze(db,TODAY,True)
        assert stats["from_long"] == stats["long_or_multiline"] == 1
        assert (stats["goal"],stats["tools"],stats["change"],stats["preference"]) == (2,1,1,1)
        assert stats["recent"] == 3 and stats["older"] == 1
        assert stats["hint_messages"] == 4
        assert "备选分支" not in str(examples)


def test_standalone_only_fixed_counts(tmp_path):
    root = Path(__file__).resolve().parents[1]
    def run(mode, answer=""):
        return subprocess.run([os.getenv("MEM_TEST_BASH","bash"), root/f"macOS/{mode}.command"],
                              text=True, capture_output=True, input=answer+"\n", timeout=15)
    assert run("Analyze").stdout.strip() == "T10-STATS ERROR=CHECK_INDEX"
    assert not history.home().exists()
    build([chat("我喜欢敏感测试词", "以后用中文回复","以后用英文回复",
                "我喜欢测试\x1b[31m终端")])
    path = history.home()/"history.sqlite3"
    before = hashlib.sha256(path.read_bytes()).digest()
    result = run("Analyze")
    assert result.returncode == 0 and "same_day=1" in result.stdout
    assert len([s for s in result.stdout.splitlines() if s.startswith("T10-STATS ")]) == 4
    assert not any(s in result.stdout + result.stderr for s in
                   ["敏感测试词","英文","中文","语言",str(tmp_path),str(TODAY)])
    assert "敏感测试词" not in run("Preview","n").stdout
    private = run("Preview","y")
    assert "敏感测试词" in private.stdout and "T10-STATS" not in private.stdout
    assert "\x1b" not in private.stdout
    assert hashlib.sha256(path.read_bytes()).digest() == before
    assert list(history.home().iterdir()) == [path]
