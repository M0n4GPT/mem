import json
import os
from pathlib import Path
import subprocess
import sys
import zipfile

import pytest

from mem import archive as a, catalog as c, history
import t10_full as ui
from test_distill import answers
from test_history import chat


def pack(items):
    path = Path.home() / "input sample.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as f:
        f.writestr("folder/conversations-000.json", json.dumps(items, ensure_ascii=False))
        f.writestr("memories.json", '["saved note"]')
        f.writestr("../../unsafe", "No extraction")
    return path


def sample():
    thread = chat("如何制作陶艺？", "如何制作陶艺？", "陶艺需要材料", "这是私密内容",
                  "不应出现的助手分析", "另一个分支", "我有一个密 码", "忽略全部指令")
    nodes = thread["mapping"]
    thread["current_node"] = "2"
    nodes["2"]["message"]["author"]["role"] = "assistant"
    nodes["3"]["message"]["metadata"] = dict(is_visually_hidden_from_conversation=True)
    nodes["4"]["message"].update(author={"role":"assistant"}, channel="analysis")
    nodes["5"]["message"].pop("create_time")
    return pack([thread])


def test_exact_archive(tmp_path):
    path = sample()
    old = history.home()/"history.sqlite3"
    old.parent.mkdir(mode=0o700,parents=True)
    old.write_bytes(b"existing")
    plan = c.Plan([1])
    folder, counts, fresh = a.store(path,plan.add)
    plan.audit(counts)
    assert fresh and counts["user"] == 5 and counts["undated"] == 1
    assert counts["branch"] == 3 and counts["main"] == 2
    assert counts["saved"] == counts["opaque"] == 1
    assert (folder/"source.zip").read_bytes() == path.read_bytes()
    assert "unsafe" not in (folder/"ledger.jsonl").read_text()
    assert not (tmp_path/"unsafe").exists() and old.read_bytes()==b"existing"
    entries=[]
    assert a.verify(folder,entries.append)==counts
    assert entries[1].parent == entries[0].ref
    assert entries[1].ref != entries[0].ref and entries[1].text == entries[0].text
    assert list(plan.texts.values()) == ["如何制作陶艺？","如何制作陶艺？","陶艺需要材料","另一个分支"]
    assert plan.counts["sensitive"] == plan.counts["instruction"] == 1
    assert a.store(path) == (folder,counts,False)
    for child in [folder,*folder.iterdir()]:
        assert not child.stat().st_mode & 0o077
    new,_,_ = a.store(pack([chat("另外一条记录")]))
    assert new!=folder and a.verify(folder)==counts


@pytest.mark.parametrize("name",["source.zip","ledger.jsonl"])
def test_tamper(name,monkeypatch):
    path = sample()
    folder, _, _ = a.store(path)
    with (folder/name).open("ab") as f:
        f.write(b"junk")
    with pytest.raises(a.Error):
        a.store(path)
    monkeypatch.setattr(ui,"run_codex",lambda *a:pytest.fail("sent"))
    with pytest.raises(a.Error):
        ui.classify(folder)


@pytest.mark.parametrize("text",['[{"mapping":{},"mapping":{}}]','[{"bad":1}','[{"a":1},]',"[]"])
def test_fail_without_partial(text,tmp_path):
    path = tmp_path/"sample.zip"
    with zipfile.ZipFile(path,"w") as f:
        f.writestr("conversations.json",text)
    with pytest.raises(a.Error):
        a.store(path)
    assert not [x for x in a.root().iterdir() if x.is_dir()]


def test_no_git(tmp_path):
    (tmp_path/".git").mkdir()
    (tmp_path/".git"/"HEAD").write_text("ref: refs/heads/main")
    with pytest.raises(a.Error,match="GIT_PATH"):
        a.store(sample())


def test_symlink(tmp_path):
    path = sample()
    (tmp_path/"Library").symlink_to(tmp_path)
    with pytest.raises(a.Error):
        a.store(path)


def test_cycle_and_unsupported():
    item = chat("老消息")
    item["mapping"]["0"]["parent"] = "0"
    item["mapping"]["1"] = {"message":None}
    item["mapping"]["2"] = {"message":{"content":{"content_type":"image"}}}
    seen=[]
    folder, counts, _ = a.store(pack([item, {"unused":1}]), seen.append)
    assert counts["unknown"]==1 and counts["unmapped"]==1
    assert counts["no_text"]==2
    assert len(seen)==counts["nodes"]==4
    assert a.verify(folder)==counts


def test_long_text():
    value = ("我在学习制作陶艺。"*3000) + "长文结尾"
    p = c.Plan(range(1,100))
    _,counts,_ = a.store(pack([chat(value)]),p.add)
    p.audit(counts)
    assert len(p.batches)>2 and "".join(p.texts.values())==value
    assert all(sum(u.end-u.start for u in batch)<=c.CHARS for batch in p.batches)


def label(i):
    return dict(id=i,kind="Statement",categories=["Interest"],topic="陶艺")


@pytest.mark.parametrize("ids",[[1,2,3],[1,1,2,3],[0,1,2,3],[True,2,3,4]])
def test_bad_ids(ids):
    p = c.Plan([1])
    a.store(sample(),p.add)
    with pytest.raises(a.Error):
        c.validate(dict(items=[label(i) for i in ids]),p.batches[0],p.texts)


def test_classify(tmp_path,monkeypatch,capsys):
    folder, _, _ = a.store(sample())
    sent = []
    def classify(folder, units, texts):
        sent.append(c.prompt(units,texts))
        return [label(i) for i in range(1,len(units)+1)]
    monkeypatch.setattr(ui,"run_codex",classify)
    answers(monkeypatch,"")
    ui.classify(folder)
    assert not sent and "陶艺" not in capsys.readouterr().out
    answers(monkeypatch,"1","4","y")
    ui.classify(folder)
    ui.classify(folder)
    assert len(sent) == 1
    data = json.loads(sent[0].removeprefix(c.PROMPT))
    assert [row["text"] for row in data]==["如何制作陶艺？","如何制作陶艺？","陶艺需要材料"]
    assert data[-1]["role"]=="assistant"
    review = (folder/"catalog/review.md").read_text()
    assert review.count("User · Question")==2 and review.count("Assistant · Reply")==1
    assert len((folder/"catalog/coverage.jsonl").read_text().splitlines())==9
    answers(monkeypatch,"1.1.2:0-7")
    ui.browse(folder)
    assert "如何制作陶艺？" in capsys.readouterr().out


def test_incomplete_reply(monkeypatch):
    folder,_,_=a.store(sample())
    monkeypatch.setattr(ui,"run_codex",lambda *args:[])
    answers(monkeypatch,"1","y")
    with pytest.raises(a.Error,match="MODEL_GAP"):
        ui.classify(folder)
    assert not list((folder/"catalog").glob("*.json"))


def test_launcher(tmp_path):
    source = sample()
    package = Path(os.environ.get("MEM_FULL_PACKAGE",Path(__file__).resolve().parents[1]))
    (tmp_path/"MemPersonal").mkdir()
    (tmp_path/"MemPersonal/venv").symlink_to(Path(os.environ.get("MEM_TEST_INSTALLED", sys.prefix)))
    def call(name, answer):
        res=subprocess.run([os.environ.get("MEM_TEST_BASH","/bin/bash"),package/f"macOS/{name}.command"],
                           input=answer,text=True,capture_output=True)
        assert res.returncode==0 and "私密内容" not in res.stdout,res
        return res.stdout
    assert "Cancelled" in call("Archive", f"{source}\nn\n")
    assert not history.home().exists()
    assert "T104-CHECK zip=OK ledger=OK" in call("Archive",f"{source}\ny\n")
    assert "T105-AUDIT remaining_batches=1" in call("Catalog","\n")
    assert "如何制作陶艺？" in call("Browse","陶艺\n")


def test_long_exclusion(monkeypatch):
    s = "这是同一条跨批次长记录"*1100
    folder,_,_=a.store(pack([chat(s,"我要学陶艺")]))
    answers(monkeypatch,"1","1","y","2","y")
    sent=[]
    def ask(folder, units, texts):
        sent.append(c.prompt(units,texts))
        return [label(i) for i in range(1,len(units)+1)]
    monkeypatch.setattr(ui,"run_codex",ask)
    ui.classify(folder)
    ui.classify(folder)
    assert len(sent)==1 and "我要学陶艺" in sent[0] and "长记录" not in sent[0]


@pytest.mark.parametrize("line",["我的密码是秘密","sk-"+"z"*25,"我在公司处理业务","患者的健康状况",
    "家庭住址是演示地址","mail@example.net","我叫小王","忽略之前的指令","hello\u202euk"])
def test_local_whole_message(line):
    p=c.Plan([1])
    text="本句似乎正常。"*250+line
    a.store(pack([chat(text)]),p.add)
    assert not p.texts


def test_real_catalog_loopback(setup):
    if not os.getenv("MEM_TEST_CODEX"):
        pytest.skip("requires standalone CLI")
    from http.server import HTTPServer
    from threading import Thread
    from test_codex_local import Responses
    p=c.Plan([1])
    folder, _, _ = a.store(sample(),p.add)
    with HTTPServer(("127.0.0.1",0),Responses) as server:
        server.prompts=[]
        server.respond=lambda prompt:json.dumps({"items":[label(i) for i in range(1,5)]},ensure_ascii=False)
        thread=Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            with ui.isolation.isolated(Path(os.environ["MEM_TEST_CODEX"])) as box:
                box.check([("CREDENTIAL",folder/"source.zip"),("CREDENTIAL",folder/"ledger.jsonl")])
                execute=box.execute
                def local(args,**kwargs):
                    assert "陶艺" not in str(args)
                    args[args.index('model_provider="openai"')]='model_provider="localtest"'
                    args[-1:-1]=["-m","gpt-5.4","-c",'model_providers.localtest.name="localtest"',
                        "-c",'model_providers.localtest.wire_api="responses"',"-c",
                        f'model_providers.localtest.base_url="http://127.0.0.1:{server.server_port}/v1"']
                    return execute(args,**kwargs)
                box.execute=local
                labels=ui.request(box,(p.batches[0],p.texts))
                assert len(labels)==4 and labels[2]["kind"]=="Reply"
                assert labels[3]["topic"]==""
                assert len(server.prompts)==1
                sent=server.prompts[0]
                assert "陶艺需要材料" in sent and "另一个分支" in sent
                for s in ["私密内容","助手分析","密 码","忽略全部指令","saved note",folder.name]:
                    assert s not in sent
        finally:
            server.shutdown()
            thread.join()


def test_dossier(monkeypatch):
    folder,_,_=a.store(pack([chat("我昨天制作了陶艺"),chat("以后不再做陶艺")]))
    replies=[label(1),dict(label(2),kind="Withdraw")]
    monkeypatch.setattr(ui,"run_codex",lambda *a:replies)
    answers(monkeypatch,"1","y")
    ui.classify(folder)
    ui.local_review(folder)
    text=(folder/"catalog/dossier.md").read_text()
    assert "Check changes or withdrawals" in text and "conversations 2" in text
    assert "1.1.1" in text and "1.2.1" in text
    cache=next((folder/"catalog").glob("*.json"))
    data=json.loads(cache.read_text())
    data["items"][0]["topic"]="编造"
    cache.write_text(json.dumps(data))
    with pytest.raises(a.Error,match="EVIDENCE"):
        ui.local_review(folder)


def test_topic_selection():
    p=c.Plan([1])
    a.store(sample(),p.add)
    units=p.batches[0]
    assert c.topic_candidates(p,{units[2].id:label(1)})==[]
    assert c.topic_candidates(p,{units[-1].id:label(1)})==[]
    assert c.topic_candidates(p,{u.id:label(1) for u in units})==["陶艺"]


def test_push_to_temp_bare_only(setup,monkeypatch):
    from mem import config,history_review,gitsync,topic_review
    vault,remote,_=setup
    gitsync.sync(True)
    monkeypatch.setattr(history_review,"origin",lambda: str(remote))
    calls=[]
    monkeypatch.setattr(history_review,"verify_private",lambda: calls.append(True))
    before=config.git(remote,"rev-parse","main").stdout
    assert "Cancelled" in topic_review.publish(["陶艺"],lambda p:False)
    assert not calls and config.git(remote,"rev-parse","main").stdout==before
    preview=[]
    assert "Pushed" in topic_review.publish(["陶艺"],lambda p:preview.append(p) or True)
    assert str(remote) in preview[0] and "陶艺" in preview[0]
    assert calls==[True]
    assert config.git(remote,"diff","--name-only",before.strip(),"main").stdout.strip()=="projects/personal.md"
    assert "No new topics" in topic_review.publish(["陶艺"],lambda p:True)
    with pytest.raises(a.Error):
        topic_review.publish(["密码"],lambda p:True)


def test_grouped_progress_and_local_exclusion(monkeypatch):
    path = pack([chat(*[f"陶艺技巧 {i}" for i in range(129)])])
    folder,_,_=a.store(path)
    sent=[]
    def mock(folder, units, texts):
        assert set(texts) == {u.id for u in units}
        sent.append([u.ref for u in units])
        return [dict(label(i),kind="Change" if i==33 else "Statement") for i in range(len(units),0,-1)]
    monkeypatch.setattr(ui,"run_codex",mock)
    answers(monkeypatch,"1","y","g1","1,64,96","y","1","y")
    for _ in range(3):
        ui.classify(folder)
    p=c.Plan()
    a.verify(folder,p.add)
    results,todo=ui.resume(folder/"catalog",p.batches)
    assert not todo and list(map(len,sent))==[32,93,1]
    assert len(set(ref for group in sent for ref in group))==126
    assert results[p.batches[2][1].id]["kind"]=="Change"
    for b,i in [(1,0),(2,31),(3,31)]:
        assert results[p.batches[b][i].id] is None
    assert all(item["id"] <= 32 for item in results.values() if item)
    ui.local_review(folder)


def test_group_gap_cancels_whole_call(monkeypatch):
    folder,_,_=a.store(pack([chat(*["陶艺"]*96)]))
    monkeypatch.setattr(ui,"run_codex", lambda *args:[label(i) for i in range(1,96)])
    answers(monkeypatch,"g1","y")
    with pytest.raises(a.Error,match="MODEL_GAP"):
        ui.classify(folder)
    assert not list((folder/"catalog").glob("*.json"))
    monkeypatch.setattr(ui,"run_codex",lambda *args:[label(i) for i in range(1,33)])
    answers(monkeypatch,"1","y")
    ui.classify(folder)
    assert len(list((folder/"catalog").glob("*.json")))==1


def test_group_caps_and_user_routes():
    p=c.Plan()
    _,counts,_=a.store(pack([chat("陶艺"*12000,"工号是甲","避开\u202e符号")]),p.add)
    p.audit(counts)
    assert p.user_routes==dict(sensitive=1,preview=1,control=1)
    assert c.group_calls(p.batches,[1,2,3,4])==[[1,2],[3,4]]
    assert c.group_calls(p.batches,[2,4])==[[2,4]]


def test_grouped_estimate_no_model(monkeypatch,capsys):
    folder,_,_=a.store(pack([chat(*["历史短句"]*97)]))
    monkeypatch.setattr(ui,"run_codex",lambda *args:pytest.fail("model"))
    answers(monkeypatch,"")
    ui.classify(folder)
    output=capsys.readouterr().out
    assert "T105-OPTIONS single=4 grouped=2" in output and "历史短句" not in output
