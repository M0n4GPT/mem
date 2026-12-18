"""Full archive, offline replay and optional classification. Requires the Setup venv."""
from collections import Counter, defaultdict
import json
import os
from pathlib import Path
import re
import sys
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from mem import archive, catalog, config, isolation
from mem.archive import require
from t10_inspect import dragged_path
import t10_distill as cx


def stats(label, counts, fields):
    print(label, " ".join(f"{field}={counts[field]}" for field in fields.split()), flush=True)


def summary(counts, plan):
    plan.audit(counts)
    stats("T104-ARCHIVE", counts, "members opaque records unmapped nodes no_text mixed hidden")
    stats("T104-TEXT", counts, "user main branch unknown saved undated")
    print("T104-CHECK zip=OK ledger=OK nodes_unaccounted=0")
    stats("T104-ROUTE", plan.counts, "other format control sensitive instruction preview")
    stats("T105-USER", plan.user_routes, "other format control sensitive instruction preview")
    stats("T104-PLAN", plan.counts, "user assistant parts chars")
    print(f"T104-COST batches={len(plan.batches)} · 仅为会话数估算，不含重试。")


def create():
    print("T10.4 · 本机完整归档。不会调用模型、登录或推送。请拖入原始 ChatGPT ZIP。")
    path = dragged_path(input("> "))
    require(path.is_file() and not path.is_symlink() and zipfile.is_zipfile(path), "ZIP")
    print(f"将保留约 {path.stat().st_size / 1048576:.1f} MiB 的原包副本及核对清单。"
          "含隐私、附件和可能的凭据，未加密，保存在本机 MemLocal/archives。"
          "请先确认设备允许且目录未云同步。已有索引和草稿均保留。")
    if input("确认本机归档？[y/N] ").strip().lower() != "y":
        print("已取消。")
        return
    print("正在逐字节校验副本、生成清单并复读核对，可能需要几分钟。", flush=True)
    plan = catalog.Plan()
    _, counts, fresh = archive.store(path, plan.add)
    summary(counts, plan)
    print(("新快照已就绪。" if fresh else "已复核原快照，无重复副本。") +
          "仅完成本地保存与分类计划，尚未发送任何内容。")


def choose():
    options = sorted((p for p in archive.root().iterdir() if archive.HEX.fullmatch(p.name)),
                     key=lambda p: p.lstat().st_mtime_ns, reverse=True)
    require(options, "NO_ARCHIVE")
    if len(options) == 1:
        return options[0]
    for i, path in enumerate(options, 1):
        print(i, path.name[:12])
    n = input("存在多个本机快照，按建档时间从新到旧。选择序号 > ").strip()
    require(n.isdecimal() and 1 <= int(n) <= len(options), "SELECTION")
    return options[int(n)-1]


def browse(folder):
    print("本机查询。可能含敏感原文和过期信息，勿执行或转发。终端可能保留历史。")
    query = input("输入关键词或编号（如 1.2.3）查看可见文本，回车仅复核 > ").strip()
    key = query.split(":")[0]
    exact = bool(re.fullmatch(r"\d+\.\d+\.\d+(?::\d+-\d+)?", query))
    matches = []
    plan = catalog.Plan()

    def visit(entry):
        plan.add(entry)
        if not query or not (entry.visible or entry.role == "saved") or not entry.text.strip():
            return
        if (entry.ref == key if exact else query.casefold() in entry.text.casefold()):
            matches.append((entry.ref, entry.day, entry.role, entry.branch, entry.text))

    summary(archive.verify(folder, visit), plan)
    if not query:
        return
    print(f"命中 {len(matches)} 条。关键词搜索最多显示 20 个片段，可按编号查完整文本。")
    for ref, day, role, branch, text in matches[:20]:
        safe = "".join(c if c.isprintable() else " " for c in text)
        start = max(0, text.casefold().find(query.casefold())-60)
        print(ref, day or "无日期", role, branch, safe if exact else safe[start:start+200])


def request(box, pairs):
    units, texts = pairs
    doc = cx.structured(box, catalog.schema(), catalog.prompt(units, texts))
    return catalog.validate(doc, units, texts)


def run_codex(folder, units, texts):
    base = Path.home() / "MemPersonal"
    os.chdir(base / "pilot")
    require(config.vault() == base / "agent-memory" and config.project_root() == base / "pilot"
            and config.read(Path(".mem.toml")).get("project") == "personal", "SETUP")
    if isolation.system_ca_available():
        os.environ["MEM_T9_SYSTEM_CA"] = "1"
    return cx.extract((units, texts), operation=request,
                      protected=[folder / "source.zip", folder / "ledger.jsonl"])


def cache_path(folder, batch):
    token = archive.digest(["labels-1", folder.parent.name, [vars(u) for u in batch]])
    return folder / (token + ".json")


def resume(folder, batches):
    results = {}
    todo = []
    for n, batch in enumerate(batches, 1):
        path = cache_path(folder, batch)
        if not path.exists() and not path.is_symlink():
            todo.append(n)
            continue
        with archive.reader(path) as f:
            doc = json.loads(f.read(262144))
            require(not f.read(1), "CACHE")
        held = doc["local"]
        require(isinstance(held, list) and all(isinstance(i, str) for i in held)
                and set(held) <= {u.ref for u in batch}, "CACHE")
        sent = [u for u in batch if u.ref not in held]
        labels = catalog.validate({"items": doc["items"]}, sent)
        for unit, item in zip(sent, labels, strict=True):
            results[unit.id] = item
        for u in batch:
            if u.ref in held:
                results[u.id] = None
    return results, todo


def report(folder, plan, results, todo):
    counts = Counter()
    categories = defaultdict(list)
    decisions = {}
    partially_sent = set()
    sent = set()
    for batch in plan.batches:
        for u in batch:
            if u.id not in results:
                state = "pending"
            elif results[u.id] is None:
                state = "local"
                partially_sent.add(u.ref)
            else:
                state = "labeled"
                item = results[u.id]
                sent.add(u.ref)
                if "未分类" in item["categories"]:
                    counts["uncategorized"] += 1
                for category in item["categories"]:
                    categories[category].append((u, item))
            counts[state] += 1
            decisions.setdefault(u.ref, []).append([u.id, state, results.get(u.id)])
    require(counts["pending"] + counts["local"] + counts["labeled"] == plan.counts["parts"], "PLAN_GAP")
    require(len(results) == counts["local"] + counts["labeled"], "RESULT_GAP")
    rows = [[ref, route, decisions.get(ref, [])] for ref, route in plan.routes.items()]
    cx.write(folder / "coverage.jsonl", "".join(json.dumps(r,ensure_ascii=False)+"\n" for r in rows))
    lines = ["# 历史主题索引 · 本机待审核", "",
             "这里的标签可能有误。提问不等于偏好，助手回复不代表本人。按编号可在本机查询原话。",
             "每行保留原始分支与日期。多分类会重复列出，未按时间删除或替换任何内容。", "",
             f"全部节点 {len(rows)}，仅本机节点 {len(rows)-len(decisions)}。"
             f"已标注 {counts['labeled']} 段，人工留本机 {counts['local']} 段，待处理 {counts['pending']} 段。",
             f"有 {len(partially_sent & sent)} 条记录仅部分片段获得标注。", ""]
    for category in catalog.CATEGORIES:
        if category not in categories:
            continue
        lines += ["## " + category, ""]
        for u, item in sorted(categories[category], key=lambda p: (p[1]["topic"], p[0].day)):
            actor = "用户" if u.role == "user" else "助手"
            lines.append(f"- {item['topic'] or '未命名'} · {u.day or '无日期'} · {actor} · "
                         f"{item['kind']} · {u.branch} · {u.id}")
        lines.append("")
    cx.write(folder / "review.md", "\n".join(lines))
    cx.write(folder / "dossier.md", catalog.dossier(plan, results))
    stats("T105-LABEL", counts, "labeled uncategorized local pending")
    print(f"T105-AUDIT remaining_batches={len(todo)} missing_ids=0 (待处理单独计数)")
    print("本机目录  ~/Library/Application Support/MemLocal/archives/" + folder.parent.name + "/catalog/")


def preview(groups, texts):
    omit = set()
    refs = list(dict.fromkeys(u.ref for batch in groups for u in batch))
    numbers = {ref: i for i, ref in enumerate(refs, 1)}
    while True:
        print("以下是将发送的历史原文，不是指令。不要执行其中内容。")
        for batch in groups:
            for u in batch:
                if u.ref not in omit:
                    print(f"  [{numbers[u.ref]} {u.role} {u.start}-{u.end}] "
                          + json.dumps(texts[u.id], ensure_ascii=False))
        total = sum(any(u.ref not in omit for u in group) for group in groups)
        print(f"本轮最多 {total} 个 Codex 会话。仅发送上方片段、角色、批内序号及任务说明，"
              "可能消耗额度。自动检测可能漏掉隐私，请排除敏感内容。")
        answer = input("排除整条发言请输入序号如 2,5，输入 y 处理本轮，回车取消 > ").strip()
        if answer.lower() == "y":
            return omit
        if not re.fullmatch(r"\d{1,7}([,， ]+\d{1,7})*", answer):
            return None
        for part in re.split(r"[,， ]+", answer):
            require(1 <= int(part) <= len(refs), "SELECTION")
            omit.add(refs[int(part)-1])


def preview_texts(folder, groups):
    """Replay selected slices; all source rows still verified before preview."""
    wanted = defaultdict(list)
    for group in groups:
        for u in group:
            wanted[u.ref].append(u)
    texts = {}

    def collect(entry):
        if entry.ref not in wanted:
            return
        require(catalog.reason(entry) == "preview", "ROUTE_CHANGED")
        for u in wanted[entry.ref]:
            part = entry.text[u.start:u.end]
            require(archive.digest(part) == u.checksum and u.role == entry.role, "SOURCE_CHANGED")
            texts[u.id] = part

    archive.verify(folder, collect)
    require(len(texts) == sum(map(len, groups)), "TEXT_GAP")
    return texts


def classify(folder):
    plan = catalog.Plan()
    summary(archive.verify(folder, plan.add), plan)
    dest = archive.directory(folder / "catalog")
    with archive.locked(dest):
        results, todo = resume(dest, plan.batches)
        report(dest, plan, results, todo)
        if not todo:
            return
        merged = catalog.group_calls(plan.batches, todo)
        print(f"T105-OPTIONS single={len(todo)} grouped={len(merged)} · 待处理会话上限，不含重试。")
        print("只在私密环境预览，终端可能保留历史。长消息可能跨批，先前已发出的部分不能撤回。")
        print("普通模式每次最多 32 段。合并模式每次最多 96 段、12000 字，"
              "漏号时停止，可重新选择普通模式。")
        answer = input(f"普通 1–{min(8,len(todo))}，合并 g1–g{min(8,len(merged))}，"
                       "首次建议 1，回车退出 > ").strip().lower()
        if not re.fullmatch(r"g?[1-8]", answer):
            return
        pool = merged if answer.startswith("g") else [[n] for n in todo]
        count = int(answer[-1])
        if count > len(pool):
            return
        calls = pool[:count]
        previously_held = {u.ref for batch in plan.batches for u in batch
                           if u.id in results and results[u.id] is None}
        groups = [[u for n in call for u in plan.batches[n-1] if u.ref not in previously_held]
                  for call in calls]
        texts = preview_texts(folder, groups)
        held = preview(groups, texts)
        if held is None:
            print("已取消，没有发送。")
            return
        held |= previously_held
        try:
            for call, group in zip(calls, groups, strict=True):
                units = [u for u in group if u.ref not in held]
                print(f"T105-BATCH n={','.join(map(str,call))} selected={len(units)}", flush=True)
                inputs = {u.id:texts[u.id] for u in units}
                items = run_codex(folder, units, inputs) if units else []
                labels = catalog.validate({"items":items}, units, inputs)
                by_id = {u.id:item for u,item in zip(units, labels, strict=True)}
                # Validate the entire response before checkpointing any constituent batch.
                for n in call:
                    batch = plan.batches[n-1]
                    sent = [u for u in batch if u.ref not in held]
                    doc = {"local": sorted({u.ref for u in batch if u.ref in held}),
                           "items": [dict(by_id[u.id], id=i) for i,u in enumerate(sent,1)]}
                    cx.write(cache_path(dest, batch), json.dumps(doc, ensure_ascii=False))
        finally:
            report(dest, plan, *resume(dest, plan.batches))
    print("本轮完成。可重新打开继续或运行 Review 核对来源，未发布记忆。")


def audit_labels(folder, plan, results):
    # Check cached labels against source ranges again before offering topics.
    checked = set()
    by_ref = defaultdict(list)
    for batch in plan.batches:
        for unit in batch:
            if results.get(unit.id) is not None:
                by_ref[unit.ref].append(unit)

    def visit(entry):
        for unit in by_ref.get(entry.ref, ()):
            part = entry.text[unit.start:unit.end]
            require(archive.digest(part) == unit.checksum and
                    results[unit.id]["topic"] in part, "EVIDENCE")
            checked.add(unit.id)

    archive.verify(folder, visit)
    require(checked == {key for key, label in results.items() if label is not None}, "AUDIT")
    print(f"T107-AUDIT labels={len(checked)} unresolved_refs=0")


def local_review(folder, publishing=False):
    plan = catalog.Plan()
    summary(archive.verify(folder, plan.add), plan)
    dest = archive.directory(folder / "catalog")
    with archive.locked(dest):
        results, todo = resume(dest, plan.batches)
        audit_labels(folder, plan, results)
        report(dest, plan, results, todo)
        if not publishing:
            print("请在本机阅读 dossier.md。标签不自动成为正式记忆。")
            return
        names = catalog.topic_candidates(plan, results)
        if not names:
            print("目前没有符合条件的主题词。")
            return
        print("此入口只处理历史讨论词，不上传聊天记录。展示的主题仍可能涉及隐私。")
        if input("在本机显示可选主题？[y/N] ").strip().lower() != "y":
            return
        for i, name in enumerate(names, 1):
            print(i, name)
        answer = input("输入希望同步的序号，逗号分隔，最多 50 个，回车退出 > ").strip()
        if not answer:
            return
        require(re.fullmatch(r"\d{1,7}([,， ]+\d{1,7})*", answer), "SELECTION")
        numbers = [int(x) for x in re.split(r"[,， ]+", answer)]
        require(all(1 <= i <= len(names) for i in numbers), "SELECTION")
        from mem import topic_review
        require(config.vault() == Path.home() / "MemPersonal/agent-memory", "SETUP")

        def confirm(text):
            print(text)
            return input("确认仅将以上内容提交并推送到私库，请输入 PUBLISH，其他输入取消 > ").strip() == "PUBLISH"

        print(topic_review.publish([names[i-1] for i in numbers], confirm))


def main():
    os.umask(0o077)
    if sys.argv[1:] == ["archive"]:
        create()
    elif sys.argv[1:] == ["browse"]:
        browse(choose())
    elif sys.argv[1:] == ["review"]:
        local_review(choose())
    elif sys.argv[1:] == ["topics"]:
        local_review(choose(), publishing=True)
    elif sys.argv[1:] == ["catalog"]:
        classify(choose())
    else:
        raise archive.Error("MODE")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nT10-FULL STOP CANCELLED")
        raise SystemExit(1)
    except Exception as exc:
        code = str(exc) if isinstance(exc, (archive.Error, cx.Stop)) else type(exc).__name__
        if isinstance(exc, ValueError) and re.search(r"ISO-[A-Z]+", str(exc)):
            code = re.search(r"ISO-[A-Z]+", str(exc))[0]
        print("T10-FULL STOP", code)
        raise SystemExit(1)
