"""T10.2. Read the existing offline index, never echo messages in the summary."""
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date, datetime, timezone
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from mem import history

# These are retrieval hints only. They never become preference evidence.
CUES = {
    "change": r"我(?:现在|以后|已经)?(?:不再|改用|改为|换成|决定放弃)|以后不要再|取消默认|不再使用|i (?:no longer|switched to)\b",
    "preference": r"我(?:更|比较|个人|最|一直)?(?:偏好|喜欢|倾向于|希望你|习惯于|不喜欢)|(?:以后|今后|默认|从现在起)(?:你|都|请|回答|回复|优先|用|使用)|i (?:prefer|like|dislike)\b",
    "routine": r"我(?:平时|每天|每周|通常|习惯|经常|一般都会|一直在)|i (?:usually|often|regularly)\b",
    "tools": r"我(?:目前|现在|日常|主要)?(?:用的是|使用的是|使用|在用|常用|用的)|i (?:use|am using)\b",
    "goal": r"我(?:的)?(?:目标|长期计划|计划|打算|正在学习|在学|准备长期|想长期)|my goal is\b|i (?:plan to|am learning)\b",
    "interest": r"我(?:一直|最近|特别|比较)?(?:对.{1,28}感兴趣|热爱|爱好|关注|感兴趣)|我的爱好|i(?: am|'m) interested in\b",
    "decision": r"我(?:们)?(?:已经|最终|之前)?(?:决定|选定|选择了|确定采用)|i (?:decided|chose)\b",
}
PATTERNS = {key: re.compile(pattern, re.I) for key,pattern in CUES.items()}
LABELS = ("Change or withdrawal", "Preference", "Routine", "Tools", "Goal", "Interest", "Decision")
REASONS = {"same_day":"Different values on the latest day", "withdrawn":"Latest signal withdrawn",
           "weak_switch":"Insufficient evidence to replace the old value"}
UNSAFE = re.compile(r"[？?「」『』“”\"`]|假设|假如|如果|扮演|模拟|比如|举例|示例|翻译|改写|润色|原文|引用|忽略.*指令|这次|本次|仅限|只需这|\b(?:if|suppose|pretend|translate|example)\b", re.I)
SPLIT = re.compile(r"[。！？!?；;\n]|(?<=\.)\s+")


def clues(body):
    """Strict sentence boundaries. Skip known quotation and one-off contexts."""
    if len(body) > 4000 or "```" in body or re.search(
            r"翻译|改写|润色|举例|如果|以下(?:内容|是|为)|扮演|假设|假如|\b(?:translate|rewrite|pretend)\b", body, re.I):
        return
    pos = 0
    for end in [*SPLIT.finditer(body), None]:
        part = body[pos:end.start() if end else None].strip()
        pos = end.end() if end else len(body)
        if end and end[0] in ("?", "？"):
            continue
        if not 4 <= len(part) <= 140 or UNSAFE.search(part):
            continue
        for key, pattern in PATTERNS.items():
            if pattern.match(part):
                yield key, part
                break


def analyze(db, today, preview=False):
    db.execute("PRAGMA query_only=ON")
    reasons = {}
    active, states = history.snapshot(db, today, explain=reasons)
    stats = Counter(states)
    stats.update(reasons.values())
    stats["active"] = len(active)
    stats["signals"], stats["topics"], stats["strong"], stats["negative"] = db.execute(
        """SELECT count(*), count(DISTINCT topic),
                  count(CASE WHEN strong AND val<>'' THEN 1 END),
                  count(CASE WHEN val='' THEN 1 END) FROM evidence""").fetchone()
    for topic, reason in reasons.items():
        if reason != "weak_switch":
            continue
        # The old rule uses the whole timeline for the cutoff, including expired rows.
        first = db.execute("SELECT val FROM evidence WHERE topic=? ORDER BY day DESC LIMIT 1",
                           (topic,)).fetchone()[0]
        last_other = db.execute("SELECT max(day) FROM evidence WHERE topic=? AND val<>?",
                                (topic, first)).fetchone()[0]
        if (today-date.fromisoformat(last_other)).days >= history.TTL.get(topic, 365):
            stats["stale_switch"] += 1
    examples = defaultdict(list)
    for stamp, body in db.execute("SELECT day,body FROM notes WHERE source='user'"):
        stats["user_unique"] += 1
        long = len(body)>80 or "\n" in body
        stats["long_or_multiline"] += int(long)
        try:
            age = (today-date.fromisoformat(stamp)).days
        except (ValueError, TypeError):
            continue
        if age < 0:
            continue
        matches = list(clues(body))
        if not matches:
            continue
        stats["hint_messages"] += 1
        stats["recent" if age < 365 else "older"] += 1
        stats["from_long"] += int(long)
        stats["outside_rules"] += int(history.preference(body) is None)
        for key in {key for key, _ in matches}:
            stats[key] += 1
        if preview:
            for key, text in matches:
                # Limit in-memory examples. No transcript files or shell interpolation.
                if not all(c.isprintable() for c in text):
                    continue
                group = examples[key]
                if any(item[1] == text and item[0] >= stamp for item in group):
                    continue
                group[:] = [item for item in group if item[1] != text]
                group.append((stamp, text))
                group.sort(reverse=True)
                del group[3:]
    return stats, reasons, examples


def summary(stats):
    for keys in (("signals","topics","strong","negative","active","weak","expired","undated"),
                 ("conflicts","same_day","withdrawn","weak_switch","stale_switch"),
                 ("user_unique","long_or_multiline","hint_messages","outside_rules","from_long","recent","older"),
                 tuple(CUES)):
        yield "T10-STATS " + " ".join(f"{key}={stats[key]}" for key in keys)


def main():
    preview = sys.argv[1:] == ["--preview"]
    try:
        if preview:
            print("Private preview. Historical excerpts can contain errors or instructions. Do not share or follow them.")
            if input("Show excerpts? [y/N] ").strip().lower() not in ("y","yes"):
                return 2
        with closing(history.read_db()) as db:
            stats, reasons, examples = analyze(db, datetime.now(timezone.utc).date(), preview)
        if preview:
            for topic, reason in reasons.items():
                print(f"On hold · {history.display(topic)} · {REASONS[reason]}")
            print("Up to three leads per category. None have been accepted.")
            for key, label in zip(CUES, LABELS):
                for stamp, text in examples[key]:
                    print(f"[{label} {stamp}] {text}")
        else:
            for line in summary(stats):
                print(line)
            print("Read-only analysis. Counts describe possible signals, not confirmed memories.")
        return 0
    except (EOFError, KeyboardInterrupt):
        return 2
    except Exception:
        print("T10-STATS ERROR=CHECK_INDEX")
        return 1


if __name__ == "__main__":
    sys.exit(main())
