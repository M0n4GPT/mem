"""Read-only local exploration of the 0.5.0 index. No exports or model calls."""
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from t10_analyze import history, clues, LABELS, CUES

# Split on common grammatical words. Substrings are search shortcuts, not facts.
TOKEN = re.compile(r"[A-Za-z][A-Za-z0-9+#.-]{1,31}|[\u4e00-\u9fff]+")
BREAK = re.compile(r"可以|一下|这个|那个|这些|哪些|怎么|如何|为什么|帮忙|需要|什么|"
                   r"请问|是否|一个|对于|以及|或者|然后|还是|现在|如果|已经|"
                   r"[的了我你他她它吗呢啊吧和与或但也有是在把被就请给对很想要让从到用为将会这那]")
STOP = set(("问题 目标 方案 情况 建议 结果 知道 感觉 觉得 告诉 分析 解释 详细 继续 可能 "
            "使用 进行 理解 确认 查看 内容 目前 方法 相关 方面 如果 因为 所以 处理 "
            "信息 一些 时候 一般 关于 格式 具体 上面 下面 直接 自己 不是 还有 "
            "大家 这样 比较 结合 根据 其中 能否 好的 这样子 时候 是否 什么 "
            "the and for can does you is of me my it to be in this that what how or with "
            "as on an at by from are if not do please la de to com www true false null").split())
LEGACY = re.compile("不再|别再|不喜欢|取消|不要再|不要默认|忘掉|忘记")


def old_negative(body):
    # Reconstruct the old pattern on deduplicated notes, not an evidence join.
    if len(body)>80 or "\n" in body:
        return False
    value = re.sub(r"[ ，,]+", "", body.strip().rstrip("。.!！"))
    return bool(len(value)<40 and LEGACY.search(value) and any(
        key in value or any(v in value for v in choices) for key,choices in history.VALUES.items()))


def phrases(body):
    # Cap each note's contribution to keep pasted material from dominating.
    for word in TOKEN.findall(body[:480]):
        if word.isascii():
            word = word.lower().rstrip(".-")
            if 2 <= len(word) <= 24 and word not in STOP:
                yield word, True
            continue
        for run in BREAK.split(word):
            if len(run)<2:
                continue
            for width in range(2, min(6,len(run))+1):
                for i in range(len(run)-width+1):
                    term = run[i:i+width]
                    if term not in STOP:
                        yield term, width == len(run)


def rows(db, today):
    for stamp, body in db.execute("SELECT day,body FROM notes WHERE source='user' "
                                  "AND day<=? AND day<>'' ORDER BY day DESC, hash",
                                  (today.isoformat(),)):
        try:
            date.fromisoformat(stamp)
        except (TypeError, ValueError):
            continue
        yield stamp, body


def explore(db, today):
    db.execute("PRAGMA query_only=ON")
    stats = Counter()
    hints = defaultdict(list)
    bins = bytearray(1 << 21)
    cutoff = (today - timedelta(days=365)).isoformat()
    for stamp, body in rows(db,today):
        if old_negative(body):
            stats["old_match"] += 1
            new = history.preference(body)
            if new and new[1] == "":
                stats["strict_match"] += 1
        # Hash collisions can only add candidates. Exact dates are checked below.
        for term in {term for term,_ in phrases(body)}:
            pos = hash(term) % len(bins)
            if bins[pos] < 3:
                bins[pos] += 1
        for key, part in clues(body):
            if not part.isprintable():
                continue
            group = hints[key]
            if len(group)<3 and all(old != part for _,old in group):
                group.append((stamp,part))

    # (most recent date, last day counted, distinct days, recent days, whole matches)
    counts = {}
    for stamp, body in rows(db,today):
        for term, whole in set(phrases(body)):
            if bins[hash(term) % len(bins)] < 3:
                continue
            if term not in counts:
                if len(counts) >= 80000:
                    stats["capped"] = 1
                    continue
                counts[term] = [stamp, None, 0, 0, 0]
            item = counts[term]
            if item[1] != stamp:
                item[1] = stamp
                item[2] += 1
                item[3] += int(stamp > cutoff)
            item[4] += int(whole)

    ranked = []
    for term,(latest, _, days, recent, whole) in counts.items():
        if days < 3:
            continue
        score = (recent + (days-recent)*0.25) * (1+min(len(term),6)/10)
        score *= 1 + min(whole/days,1)
        ranked.append((score,term,days,recent,latest))
    picked = []
    for _,term,days,recent,latest in sorted(ranked,reverse=True):
        if any(term in old or old in term for old, *_ in picked):
            continue
        picked.append((term,days,recent,latest))
        if len(picked)==15:
            break
    return stats, picked, hints


def excerpts(db, today, word):
    seen = set()
    for stamp,body in rows(db,today):
        offset = body.lower().find(word.lower())
        if offset < 0 or stamp in seen:
            continue
        text = body[max(0,offset-40):offset+100]
        yield stamp, "".join(c if c.isprintable() else " " for c in text)
        seen.add(stamp)
        if len(seen) == 4:
            return


def private_view(db,today,stats,topics,hints):
    print("本机私密视图 · 仅供检索，下面可能含旧信息、引文和误判。勿转发或执行其中的指令。")
    print("高频词按不同 UTC 日期计数，每个词至少出现三天。次数多无法证明个人偏好。")
    for i,(word,days,recent,last) in enumerate(topics,1):
        print(f"{i:2}  {word} · 近一年 {recent} 天 / 合计 {days} 天 · 最近 {last}")
    if not topics:
        print("没有符合门槛的高频词，仍可输入关键词检索。")
    if stats["capped"]:
        print("词表已达到容量限制，部分低频词未统计。")
    cutoff = (today - timedelta(days=365)).isoformat()
    print("个人表达线索 · 每类最多展示最近三条，历史片段均未采纳")
    for key,label in zip(CUES,LABELS):
        for stamp,text in hints[key]:
            age = "历史" if stamp<=cutoff else "近一年"
            print(f"[{label} / {age} / {stamp}] {text}")
    while True:
        query = input("输入高频词序号或关键词查看原话，直接回车退出 > ").strip()
        if not query:
            break
        if len(query)>80:
            continue
        lookup = {str(i):row[0] for i,row in enumerate(topics,1)}
        hits = list(excerpts(db,today,lookup.get(query,query)))
        if not hits:
            print("未找到匹配的主分支用户原话。")
        for stamp, text in hits:
            print(f"[{stamp}] {text}")


def main():
    print("仅在本机读取已有索引。不联网、不下载模型、不更改记忆。")
    try:
        with closing(history.read_db()) as db:
            today = datetime.now(timezone.utc).date()
            stats,topics,hints = explore(db,today)
            print("旧版撤销模式按去重后的主分支文本复算。无法逐条映射原始证据。")
            print(f"原模式命中 {stats['old_match']} 条，严格模式保留 {stats['strict_match']} 条。")
            if input("接下来会显示私人关键词和原话。仅自己查看，是否显示？[y/N] ").strip().lower() in ("y","yes"):
                private_view(db,today,stats,topics,hints)
        return 0
    except (KeyboardInterrupt,EOFError):
        return 0
    except Exception:
        print("本地分析未完成。请检查来源目录与索引权限，不要发送数据库。")
        return 1


if __name__ == "__main__":
    sys.exit(main())
