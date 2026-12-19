from contextlib import closing
from datetime import timedelta
from pathlib import Path
import hashlib
import os
import subprocess

import pytest

import t10_explore as explore
from mem import history
from test_history import TODAY, build, chat


@pytest.mark.parametrize("example", [
    "如何取消系统更新？", "我忘记了单位地址", "怎么取消Google订阅？", "不要忘记用中文回答",
    "取消中文课程", "我不喜欢英文电影", "帮我翻译：别再用中文回答", "这次不要再用中文回答",
])
def test_incidental_words_do_not_cancel(example):
    assert explore.old_negative(example)
    assert history.preference(example) is None


@pytest.mark.parametrize("example,topic", [
    ("不要再默认用中文回答","语言"), ("以后不要用中文回答","语言"),
    ("不要再用中文回答","语言"), ("请取消之前的编程语言偏好","编程语言"),
    ("我不再使用 macOS","系统"), ("以后不要默认用摄氏度","温度"),
    ("不再使用英制单位","单位"), ("不要再用 Markdown 排版","排版"),
    ("我不再用Python编程","编程语言"), ("忘掉之前的详略偏好","详略"),
])
def test_explicit_scope(example, topic):
    assert history.preference(example) == (topic, "", True)


def test_topic_day_counts_and_discovery(tmp_path):
    build([chat("我的目标是练习陶艺。", "陶艺课程一", "陶艺作业"),
           chat("陶艺练习",date_=TODAY-timedelta(days=3)),
           chat("学习陶艺",date_=TODAY-timedelta(days=365)),
           chat("取消中文课程","不要再用中文回答")])
    with closing(history.read_db()) as db:
        stats,topics,hints = explore.explore(db,TODAY)
        assert stats["old_match"]==2 and stats["strict_match"]==1
        assert ("陶艺",3,2,TODAY.isoformat()) in topics
        assert len(list(explore.excerpts(db,TODAY,"陶艺")))==3
        assert len(hints["goal"]) == 1
        assert all(days>=3 for _,days,_,_ in topics)


def test_private_preview_gate_and_legacy_database(tmp_path):
    build([chat("如何取消系统更新？","我喜欢私人样例","我喜欢控制符\x1b[31m")])
    path=history.home()/"history.sqlite3"
    root=Path(__file__).resolve().parents[1]
    before=hashlib.sha256(path.read_bytes()).digest()
    for answer in ("n","y"):
        proc=subprocess.run([os.getenv("MEM_TEST_BASH","bash"),root/"macOS/Explore.command"],
                      text=True,capture_output=True,input=answer+"\n私人\n\n",timeout=15)
        assert proc.returncode==0 and "strict matches 0" in proc.stdout
        assert ("私人样例" in proc.stdout)==(answer=="y")
        assert "\x1b" not in proc.stdout+proc.stderr
    assert hashlib.sha256(path.read_bytes()).digest()==before
    assert list(path.parent.iterdir())==[path]


def test_one_time_request_and_incidental_negation_leave_preferences_intact():
    assert history.preference("请不要详细回答") is None
    stats = build([chat("我主要用 macOS",date_=TODAY-timedelta(days=2)),
                   chat("如何取消系统更新？")])
    assert stats["active"] == 1 and stats["conflicts"] == 0
