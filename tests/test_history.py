import json
from datetime import date, timedelta, datetime, timezone
from pathlib import Path
import subprocess
import sys
import zipfile

import pytest
from typer.testing import CliRunner

from mem import config, context, history, history_review, gitsync
from mem.cli import app

TODAY = datetime.now(timezone.utc).date()


def chat(*lines, ident="one", date_=TODAY):
    nodes = {}
    prev = None
    for i, line in enumerate(lines):
        nodes[str(i)] = {"parent":prev,"message":{"author":{"role":"user"},
                            "content":{"content_type":"text","parts":[line]},
                            "create_time":date_.isoformat()}}
        prev = str(i)
    return {"id":ident,"mapping":nodes,"current_node":prev}


def build(items, text=None):
    path = Path.home()/"private.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("folder/conversations-000.json", json.dumps(items) if text is None else text)
        z.writestr("../never.txt","private")
        z.writestr("memories.json",'[{"text":"保留的旧记忆"}]')
    return history.build(path, history.home(), TODAY)


def test_zip(tmp_path):
    a = chat("以后用中文回答","我喜欢跑步","sk-"+"X"*40,"公司机密","这个重复","这个重复","x"*65000)
    a["mapping"]["1"]["message"]["author"]["role"]="assistant"
    stats = build([a,chat("我主要用 Python 编程","我习惯用公制")])
    assert stats["active"]==3 and stats["filtered"]==2
    assert "跑步" not in history.search("跑步")
    assert "保留" in history.search("保留")
    assert history.search("重复").count("重复")==1
    assert not (tmp_path/"never.txt").exists()
    assert history.home().stat().st_mode & 0o077 == 0
    assert (history.home()/"history.sqlite3").stat().st_mode & 0o077 == 0
    for bad in ("[{},", "{}", "[] BAD", '[1]', '[{}]'):
        with pytest.raises(ValueError):
            build([],bad)
        assert "重复" in history.search("重复")


def test_snapshot():
    earlier = TODAY-timedelta(days=5)
    old = TODAY-timedelta(days=365)
    assert build([chat("以后用中文回复","以后用英文回复")])["conflicts"]==1
    assert build([chat("以后用中文回复"),chat("以后用英文回复",date_=earlier)])["replaced"]==1
    assert build([chat("以后用英文回答",date_=old)])["expired"]==1
    assert build([chat("请用中文回答"),chat("请用中文回答")])["weak"]==1
    assert build([chat("请用中文回答"),chat("请用中文回答",ident="two")])["active"]==1
    assert build([chat("不要再用中文回答"),chat("以后用中文回答",date_=earlier)])["active"]==0
    assert build([chat("假如以后用中文回答"),chat("以后用中文回答？")])["active"]==0
    a=chat("以后用中文回答")
    a["current_node"]="missing"
    assert build([a])["active"]==0
    assert "branch" in history.search("中文")


def test_offline_command(tmp_path):
    build([chat("我主要用 macOS","敏感测试词")])
    script=Path(__file__).resolve().parents[1]/"scripts/t10_inspect.py"
    result=subprocess.run([sys.executable,"-I","-S",script,"--index"],capture_output=True,text=True,
                          input=str(tmp_path/"private.zip")+"\ny\n")
    assert result.returncode==0 and "active=1" in result.stdout, result.stdout
    assert "敏感测试词" not in result.stdout+result.stderr
    out=CliRunner().invoke(app,["recall","--keyword","敏感测试词"])
    assert out.exit_code==0 and "敏感测试词" in out.output


def test_publish(setup,monkeypatch):
    root,remote,project=setup
    gitsync.sync(True)
    monkeypatch.setattr(history_review,"origin",lambda: str(remote))
    monkeypatch.setattr(history_review,"verify_private",lambda:None)
    before=config.git(remote,"rev-parse","HEAD").stdout
    build([chat("以后用简体中文回答","我习惯用摄氏度","only-on-local")])
    cli=CliRunner()
    out=cli.invoke(app,["history-publish"],input="n\n")
    assert out.exit_code==0 and "Cancelled" in out.output and "Simplified Chinese" in out.output
    assert config.git(remote,"rev-parse","HEAD").stdout==before
    out=cli.invoke(app,["history-publish","--omit","Temperature"],input="y\n")
    assert out.exit_code==0 and "Pushed" in out.output, out.output
    assert config.git(remote,"diff","--name-only",before.strip(),"HEAD").stdout.strip()==history.TARGET
    raw=config.git(remote,"show","HEAD:"+history.TARGET).stdout
    assert "Simplified Chinese" in raw and "only-on-local" not in raw and "Temperature" not in raw
    assert "Simplified Chinese" not in context.build()
    (project/".mem.toml").write_text('project="personal"')
    assert "Simplified Chinese" in context.build() and "Simplified Chinese" not in context.build(profile=True)
    assert "Simplified Chinese" not in context.build(now=datetime.now(timezone.utc)+timedelta(days=366))
    assert "No changes" in cli.invoke(app,["history-publish","--omit","Temperature"]).output
    assert cli.invoke(app,["history-publish","--clear"],input="y\n").exit_code==0
    assert "Simplified Chinese" not in context.build()


def test_reject_wrong_remote(setup):
    build([chat("以后用简体中文回答")])
    with pytest.raises(ValueError,match="private"):
        history_review.publish([],False,lambda _:True)


def test_no_raw():
    with pytest.raises(ValueError):
        history.parse(history.TITLE+"\n- 语言 | 恶意外部内容 | 2000-01-01 | 2000-12-31\n")


def test_split_and_roles(tmp_path):
    a = chat("Please always answer in English.", "以后请优先使用简体中文回答", "私密信息")
    a["mapping"]["1"]["message"]["metadata"]={"is_visually_hidden_from_conversation": True}
    a["mapping"]["2"]["message"]["author"]["role"]="tool"
    path=tmp_path/"sample.zip"
    with zipfile.ZipFile(path,"w",zipfile.ZIP_DEFLATED) as z:
        z.writestr("conversations_001.json",json.dumps([a]))
        z.writestr("conversations-002.json",json.dumps([chat("我的文字","我的文字")]))
        z.writestr("chat.html","不可执行")
    stats=history.build(path,history.home(),TODAY)
    assert stats["user"]==3 and stats["duplicates"]==1 and stats["unique"]==2
    assert stats["active"]==1 and "私密信息" not in history.search("私密信息")
    assert history.preference("以后请优先使用简体中文回答")==("语言","简体中文",True)


def test_scope_and_recheck(setup,monkeypatch):
    root,remote,_=setup
    gitsync.sync(True)
    monkeypatch.setattr(history_review,"origin",lambda: str(remote))
    monkeypatch.setattr(history_review,"verify_private",lambda:pytest.fail("unexpected GitHub"))
    build([chat("以后用中文回复")])
    def change(_):
        build([chat("以后用英文回复")])
        return True
    with pytest.raises(ValueError,match="changed"):
        history_review.publish([],False,change)
    assert not (root/history.TARGET).exists()
