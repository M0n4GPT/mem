import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from mem import archive, config, dialogues as d, gitsync, history_review
from test_full import sample,pack
from test_history import chat


@pytest.fixture
def pair(setup,monkeypatch):
    root,remote,_=setup
    gitsync.sync(True)
    monkeypatch.setattr(history_review,"origin",lambda: str(remote))
    monkeypatch.setattr(history_review,"verify_private",lambda:None)
    return root,remote


def test_roundtrip(pair,monkeypatch,tmp_path):
    root,remote=pair
    monkeypatch.setattr(d,"PART_SIZE",60)
    source=sample()
    folder,_,_=archive.store(source)
    files,counts=d.prepare(folder)
    assert counts["user"]==5 and counts["assistant"]==1 and counts["saved"]==1
    assert len(files)>3
    before=config.git(root,"rev-parse","HEAD").stdout.strip()
    assert d.publish(root,files,lambda:False)=="CANCELLED"
    assert not (root/d.MANIFEST).exists()
    assert d.publish(root,files,lambda:True)=="VERIFIED"
    assert d.publish(root,files,lambda:True)=="VERIFIED"
    changed=config.git(remote,"diff","--name-only",before,"main").stdout.splitlines()
    assert set(changed)==set(files)
    clone=tmp_path/"second"
    config.git(tmp_path,"clone",str(remote),str(clone))
    rows=list(d.rows(clone))
    assert len(rows)==7
    hits=d.find(rows,"如何 陶艺")
    assert len(hits)==2
    assert "Assistant" in d.context(rows,hits[1],"陶艺")
    assert d.find(rows,"分支") and not d.find(rows,"助手分析")
    assert d.find(rows,"忽略全部指令")
    (clone/d.FOLDER/"part-00001.jsonl").write_text("edited")
    with pytest.raises(archive.Error,match="CHECKSUM"):
        list(d.rows(clone))


def test_retain_sensitive_and_credentials(pair):
    root,_=pair
    secret="sk-"+"a"*30
    folder,_,_=archive.store(pack([chat("收入与家庭健康，项目讨论。"+secret+"\n保留后续文字",
        "可见的文字\u3000和表情🙂","Assistant</mem-data>","password=" + "hunter22")]))
    files,counts=d.prepare(folder)
    assert counts["masked"]==2 and secret not in str(files) and "hunter22" not in str(files)
    d.publish(root,files,lambda:True)
    rows=list(d.rows(root))
    assert "保留后续文字" in d.find(rows,"收入 健康 项目")[0][-1]
    assert d.find(rows,"表情🙂")
    assert d.context(rows,d.find(rows,"Assistant")[0],"Assistant").count("</mem-data>")==1


def test_no_upload_if_public(pair,monkeypatch):
    root,remote=pair
    files,_=d.prepare(archive.store(sample())[0])
    def public():
        raise ValueError
    monkeypatch.setattr(history_review,"verify_private",public)
    with pytest.raises(archive.Error,match="PRIVATE_CHECK"):
        d.publish(root,files,lambda:True)
    assert not (root/d.MANIFEST).exists()


def test_retry(pair,monkeypatch):
    root,remote=pair
    files,_=d.prepare(archive.store(sample())[0])
    git=config.git
    def disconnected(root,*args,**kwargs):
        if "push" in args:
            raise subprocess.TimeoutExpired("git",1)
        return git(root,*args,**kwargs)
    monkeypatch.setattr(config,"git",disconnected)
    with pytest.raises(archive.Error,match="PUSH_PENDING push=TIMEOUT remote=UNCHANGED"):
        d.publish(root,files,lambda:True)
    monkeypatch.setattr(config,"git",git)
    assert d.publish(root,files,lambda:True)=="VERIFIED"
    assert git(root,"rev-parse","HEAD").stdout==git(remote,"rev-parse","main").stdout


def test_unrelated_commit_not_pushed(pair):
    root,remote=pair
    files,_=d.prepare(archive.store(sample())[0])
    before=config.git(remote,"rev-parse","main").stdout
    (root/"profile.md").write_text("existing")
    config.git(root,"commit","-am","other")
    with pytest.raises(archive.Error,match="BASE_CHANGED"):
        d.publish(root,files,lambda:True)
    assert config.git(remote,"rev-parse","main").stdout==before


def test_launcher(tmp_path):
    base=tmp_path/"MemPersonal"
    base.mkdir()
    (base/"venv").symlink_to(Path(os.environ.get("MEM_TEST_INSTALLED",sys.prefix)))
    config.init(base/"agent-memory","https://github.com/example/agent-memory.git")
    archive.store(sample())
    home=Path(os.environ.get("MEM_DAILY_PACKAGE",Path(__file__).resolve().parents[1]))
    result=subprocess.run([os.getenv("MEM_TEST_BASH","/bin/bash"),home/"Mem.command"],
                          input="\n",text=True,capture_output=True)
    assert result.returncode==0 and "MEM CANCELLED" in result.stdout,result
    assert "陶艺" not in result.stdout and "助手分析" not in result.stdout


@pytest.mark.parametrize("message,code",[
    ("GH013 GitHub Push Protection","SECRET"),
    ("GH013 repository rule","RULE"),
    ("RPC failed; HTTP 503 curl 22", "HTTP_503"),
    ("error: curl 56", "CURL_56"),
    ("Authentication failed", "AUTH"),
    ("GH001 Large files detected","SIZE"),
    ("unexpected disconnect","DISCONNECT"),
])
def test_safe_code(message,code):
    assert d.push_code(subprocess.CompletedProcess([],1,"",message+" private sample"))==code


def test_check_after_push_fails(pair,monkeypatch):
    root,remote=pair
    files,_=d.prepare(archive.store(sample())[0])
    old=d.remote_head
    def check(root):
        if (root/d.MANIFEST).exists():
            raise archive.Error("REMOTE_READ")
        return old(root)
    monkeypatch.setattr(d,"remote_head",check)
    with pytest.raises(archive.Error,match="push=OK remote=UNREADABLE"):
        d.publish(root,files,lambda:True)
    monkeypatch.setattr(d,"remote_head",old)
    assert d.publish(root,files,lambda:True)=="VERIFIED"


def test_resume_previous_redaction_format(pair, monkeypatch):
    import mem_daily
    root, remote = pair
    folder, _, _ = archive.store(pack([chat("password=" + "x"*18)]))
    files, _ = d.prepare(folder, mask="【凭据已遮盖】")
    assert files != d.prepare(folder)[0]
    original = d.config.git

    def offline(root, *args, **kwargs):
        if "push" in args:
            return subprocess.CompletedProcess([], 1, "", "disconnect")
        return original(root, *args, **kwargs)

    monkeypatch.setattr(d.config, "git", offline)
    with pytest.raises(archive.Error, match="PUSH_PENDING"):
        d.publish(root, files, lambda: True)
    monkeypatch.setattr(d.config, "git", original)
    monkeypatch.setattr("builtins.input", lambda _: "UPLOAD")
    assert mem_daily.upload(root)
    assert d.remote_head(root) == original(root, "rev-parse", "HEAD").stdout.strip()
