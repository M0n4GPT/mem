"""Local-only ChatGPT export index. No Git, network or model calls."""
from collections import Counter
from datetime import date, datetime, timezone, timedelta
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import zipfile

from .scan import scan

class ArchiveError(ValueError):
    """Only fixed error codes may reach the summary."""


MAX_ITEM = 32 * 1024 * 1024
MEMBER = re.compile(r"(conversations?|(?:saved[-_]?)?memor(?:y|ies))(?:[-_]\d+)?\.json", re.I)
SENSITIVE = re.compile(
    r"@|https?://|www\.|(?:\d[ -]?){7}|密码|口令|密钥|验证码|身份证|住址|手机号|电话|"
    r"邮箱|病历|诊断|工资|薪资|银行卡|合同|客户|内部|公司|同事|雇主|字节跳动|飞书|"
    r"\b(?:internal|confidential|bytedance|password|token|secret|credential|api[_ -]?key)\b", re.I)
# Only canonical, non-free-text values can cross the Git boundary.
VALUES = {"语言": ("中文", "简体中文", "繁体中文", "英文", "英语"),
          "详略": ("简洁", "详细"), "系统": ("macOS", "Windows", "Linux"),
          "编程语言": ("Python", "JavaScript", "TypeScript", "Go", "Rust", "Java", "Swift"),
          "单位": ("公制", "英制"), "温度": ("摄氏度", "华氏度"),
          "排版": ("Markdown", "纯文本")}
TTL = {"系统": 180, "编程语言": 180}
RULES = {
    "语言": r"(?:请|我希望|我偏好|我喜欢|我习惯|我要求)?(?:你)?(?:以后|今后|默认|平时|优先|一直|从现在起|改为|改成)?(?:都)?(?:请)?(?:优先)?(?:用|使用|以)?(简体中文|繁体中文|中文|英文|英语)(?:回答|回复|交流|沟通|输出)(?:我|问题)?",
    "详略": r"(?:我偏好|我喜欢|我希望|以后|默认|改为)(?:回答|回复|答复)(?:尽量|更)?(简洁|详细)(?:一点|一些)?",
    "系统": r"我(?:现在|平时|主要|日常|通常|一直|已经|目前)?(?:使用|用|用的是|改用|换成了)(macOS|Windows|Linux)",
    "编程语言": r"我(?:平时|主要|通常|日常|默认|现在)?(?:用|使用|偏好|改用)(Python|JavaScript|TypeScript|Go|Rust|Java|Swift)(?:编程|写代码|开发)",
    "单位": r"(?:我习惯|我偏好|我默认|以后|默认)(?:使用|用)?(公制|英制)(?:单位)?",
    "温度": r"(?:我习惯|我偏好|我默认|以后|默认)(?:温度)?(?:使用|用)?(摄氏度|华氏度)",
    "排版": r"(?:我习惯|我偏好|我默认|以后|默认)(?:使用|用)?(Markdown|纯文本)(?:排版|输出|回复|格式)",
}


def home():
    return Path.home() / "Library" / "Application Support" / "MemLocal"


def records(stream, *, decoder=None):
    """Incremental UTF-8 JSON top-level array, bounded per record."""
    decoder = decoder or json.JSONDecoder()
    with io.TextIOWrapper(stream, encoding="utf-8-sig") as f:
        buf = ""
        def token():
            nonlocal buf
            while not buf.strip():
                buf = f.read(65536)
                if not buf:
                    return ""
            buf = buf.lstrip()
            return buf[0]
        if token() != "[":
            raise ArchiveError("TOP_LEVEL")
        buf = buf[1:]
        if token() != "]":
            while True:
                if token() not in ("{", '"'):
                    raise ArchiveError("ITEM_FORMAT")
                while True:
                    try:
                        item, end = decoder.raw_decode(buf)
                        break
                    except json.JSONDecodeError:
                        if len(buf) >= MAX_ITEM:
                            raise ArchiveError("LARGE_ITEM") from None
                        more = f.read(min(MAX_ITEM - len(buf), max(len(buf), 65536)))
                        if not more:
                            raise ArchiveError("INVALID_JSON") from None
                        buf += more
                yield item
                buf = buf[end:]
                if token() != ",":
                    break
                buf = buf[1:]
        if token() != "]" or buf[1:].strip() or any(chunk.strip() for chunk in iter(lambda: f.read(65536), "")):
            raise ArchiveError("INVALID_END")


def day(value):
    try:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return datetime.fromtimestamp(value, timezone.utc).date().isoformat()
        if isinstance(value, str):
            return date.fromisoformat(value[:10]).isoformat()
    except (ValueError, OSError, OverflowError):
        pass
    return ""


def messages(item, conversation, stats):
    if not conversation:
        if isinstance(item, str):
            yield "saved", "", item
        elif isinstance(item, dict):
            text = item.get("text") or item.get("memory") or item.get("content")
            if isinstance(text, str):
                yield "saved", day(item.get("create_time") or item.get("created_at")), text
            else:
                stats["unknown"] += 1
        return
    nodes = item.get("mapping") if isinstance(item, dict) else None
    if not isinstance(nodes, dict):
        stats["unknown"] += 1
        return
    current = item.get("current_node")
    chain = set()
    while isinstance(current, str) and current in nodes and current not in chain:
        chain.add(current)
        node = nodes[current]
        current = node.get("parent") if isinstance(node, dict) else False
    trusted = bool(chain) and current is None
    for key, node in nodes.items():
        msg = node.get("message") if isinstance(node, dict) else None
        if not isinstance(msg, dict) or (msg.get("author") or {}).get("role") != "user":
            continue
        if (msg.get("metadata") or {}).get("is_visually_hidden_from_conversation"):
            continue
        content = msg.get("content") or {}
        if content.get("content_type") not in ("text", "multimodal_text"):
            continue
        parts = content.get("parts")
        if not isinstance(parts, list):
            continue
        text = "\n".join(part for part in parts if isinstance(part, str))
        yield "user" if trusted and key in chain else "branch", day(msg.get("create_time")), text


def withdrawal(value):
    """Require an explicit request and a complete preference object."""
    categories = "|".join(map(re.escape, VALUES))
    cancel = re.fullmatch(
        r"(?:请)?(?:取消|删除|清除|忘掉|忘记|重置)(?:我|我的)?(?:以前|之前|原来)?(?:的)?(?:默认)?"
        rf"({categories})(?:的)?(?:偏好|设置|默认值|记忆)", value)
    if cancel:
        return cancel[1]
    # A one-off negative formatting instruction is not a durable reset.
    if re.fullmatch(r"(?:请)?不要(?!再|默认|一直).+", value):
        return None
    match = re.fullmatch(
        r"(?:我|请)?(?:以后|今后|从现在起|现在|已经)?(?:请)?"
        r"(?:(?:不再|别再|不要再)(?:默认)?|不要默认|取消默认|不要一直|不要)"
        r"(?:使用|用|以)?(.+)", value)
    if not match:
        return None
    obj = match[1]
    suffixes = {
        "语言": r"(?:来)?(?:回答|回复|交流|沟通|输出)(?:我|问题)?",
        "详略": r"(?:地)?(?:回答|回复|答复)",
        "系统": r"(?:系统)?",
        "编程语言": r"(?:编程|写代码|开发)?",
        "单位": r"(?:单位)?",
        "温度": r"(?:表示温度)?",
        "排版": r"(?:排版|输出|回复|格式)?",
    }
    for topic, suffix in suffixes.items():
        choices = "|".join(map(re.escape, VALUES[topic]))
        if re.fullmatch(f"(?:{choices}){suffix}", obj, re.I):
            return topic
    return None


def preference(text):
    # Never infer durable facts from a quoted block, question or mixed message.
    if len(text) > 80 or "\n" in text:
        return None
    value = re.sub(r"[ ，,]+", "", text.strip().rstrip("。.!！"))
    english = re.fullmatch(r"(?:please )?(always|by default|from now on) (?:reply|respond|answer) in (english|chinese|simplified chinese|traditional chinese)", text.strip().rstrip(".!"), re.I)
    if english:
        return "语言", {"english":"英文","chinese":"中文","simplified chinese":"简体中文",
                       "traditional chinese":"繁体中文"}[english[2].lower()], True
    negative = withdrawal(value)
    if negative:
        return negative, "", True
    for key, pattern in RULES.items():
        match = re.fullmatch(pattern, value, re.I)
        if match:
            canonical = next(v for v in VALUES[key] if v.lower() == match[1].lower())
            if canonical == "英语":
                canonical = "英文"
            durable = bool(re.search("以后|今后|默认|偏好|习惯|从现在起|改用|换成|改为|改成|主要|一直", value))
            return key, canonical, durable
    return None


def snapshot(db, today, *, explain=None):
    active = []
    stats = Counter()
    for key in VALUES:
        rows = db.execute("SELECT day,val,strong,chat FROM evidence WHERE topic=? ORDER BY day DESC", (key,)).fetchall()
        if not rows:
            continue
        latest = rows[0][0]
        if not latest or latest > today.isoformat():
            stats["undated"] += 1
            continue
        expires = date.fromisoformat(latest) + timedelta(days=TTL.get(key, 365))
        if expires <= today:
            stats["expired"] += 1
            continue
        val = rows[0][1]
        cutoff = max((d for d,v,_,_ in rows if v != val), default="")
        if not val or cutoff == latest or (cutoff and not any(s for d,v,s,_ in rows if d > cutoff)):
            # Optional read-only breakdown, with deterministic same-day precedence.
            if explain is not None:
                reason = "same_day" if cutoff == latest else "withdrawn" if not val else "weak_switch"
                explain[key] = reason
            stats["conflicts"] += 1
            continue
        support = [(d,s,c) for d,v,s,c in rows if v == val and d > cutoff and
                   d > (today-timedelta(days=TTL.get(key, 365))).isoformat()]
        if not any(s for _,s,_ in support) and len({c for _,_,c in support}) < 2:
            stats["weak"] += 1
            continue
        active.append((key, val, latest, expires.isoformat()))
        if cutoff:
            stats["replaced"] += 1
    return active, stats


def build(path, dest, today):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Select a regular ZIP file")
    stats = Counter()
    with zipfile.ZipFile(path) as z:
        members = [(m, MEMBER.fullmatch(m.filename.rsplit("/",1)[-1])) for m in z.infolist()]
        members = [(m, k) for m, k in members if k and not m.is_dir()]
        if not members or len(members)>1000 or sum(m.file_size for m,_ in members)>2*1024**3:
            raise ArchiveError("MEMBERS")
        if any(m.flag_bits & 1 for m,_ in members):
            raise ArchiveError("ENCRYPTED")
        if dest.is_symlink() or dest.resolve() != dest:
            raise ArchiveError("UNSAFE_PATH")
        dest.mkdir(mode=0o700, parents=True, exist_ok=True)
        if dest.stat().st_mode & 0o077 or dest.stat().st_uid != os.getuid():
            raise ArchiveError("PERMISSIONS")
        with tempfile.TemporaryDirectory(dir=dest) as work:
            target = Path(work) / "history.sqlite3"
            db = sqlite3.connect(target)
            try:
                db.executescript("""PRAGMA temp_store=MEMORY;
                    CREATE TABLE notes(hash TEXT PRIMARY KEY,day TEXT,source TEXT,body TEXT);
                    CREATE TABLE evidence(topic TEXT,val TEXT,day TEXT,strong INTEGER,chat TEXT);""")
                for member, match in members:
                    conversation = match[1].lower().startswith("conversation")
                    with z.open(member) as f:
                        for item in records(f):
                            stats["records"] += 1
                            ident = (item.get("conversation_id") or item.get("id")) if isinstance(item,dict) else ""
                            chat = hashlib.sha256(str(ident or "unknown").encode()).hexdigest()
                            for source, stamp, raw in messages(item, conversation, stats):
                                text = raw.strip()
                                if not text:
                                    continue
                                stats["messages"] += 1
                                stats[source] += 1
                                if not stamp:
                                    stats["missing_dates"] += 1
                                try:
                                    scan(text)
                                except ValueError:
                                    stats["filtered"] += 1
                                    stats["secrets"] += 1
                                    continue
                                if len(text) > 100000 or SENSITIVE.search(text):
                                    stats["filtered"] += 1
                                    continue
                                digest = hashlib.sha256(" ".join(text.split()).encode()).hexdigest()
                                db.execute("""INSERT INTO notes VALUES (?,?,?,?) ON CONFLICT(hash)
                                    DO UPDATE SET day=excluded.day,source=excluded.source,body=excluded.body
                                    WHERE excluded.day>notes.day""", (digest,stamp,source,text))
                                if source == "user" and stamp:
                                    hit = preference(text)
                                    if hit:
                                        db.execute("INSERT INTO evidence VALUES (?,?,?,?,?)",
                                                   (*hit[:2], stamp, int(hit[2]), chat))
                stats["unique"] = db.execute("SELECT count(*) FROM notes").fetchone()[0]
                stats["duplicates"] = stats["messages"] - stats["filtered"] - stats["unique"]
                stats["signals"] = db.execute("SELECT count(*) FROM evidence").fetchone()[0]
                if stats["unique"] == 0 or stats["unknown"]:
                    raise ArchiveError("EMPTY_OR_UNKNOWN")
                active, counts = snapshot(db,today)
                stats.update(counts)
                stats["active"] = len(active)
                db.commit()
            finally:
                db.close()
            target.chmod(0o600)
            os.replace(target, dest / "history.sqlite3")
    return stats


def read_db():
    path = home() / "history.sqlite3"
    if path.is_symlink() or path.resolve() != path or not path.is_file() or path.stat().st_mode & 0o077:
        raise ValueError("Build a private local history index first")
    db = sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA temp_store=MEMORY")
    return db


def search(query, limit=12):
    if not query.strip() or len(query) > 100 or not 1 <= limit <= 50:
        raise ValueError("Enter a keyword of 1–100 characters. Limit results to 50")
    db = read_db()
    try:
        items = db.execute("""SELECT day,source,body FROM notes
            WHERE instr(lower(body),lower(?)) > 0 ORDER BY day DESC, hash LIMIT ?""",
                           (query, limit))
        lines = []
        for stamp, source, body in items:
            offset = max(0, body.lower().find(query.lower())-60)
            snippet = "".join(c if c.isprintable() else " " for c in body[offset:offset+220])
            lines.append(f"[{stamp or 'undated'} / {source}] {snippet}")
        return "\n".join(lines) or "No local matches"
    finally:
        db.close()


TITLE = "# ChatGPT preference candidates"
OLD_TITLE = "# ChatGPT · 个人偏好候选"
# The local evidence database uses stable multilingual keys.
DISPLAY = dict(zip("语言 中文 简体中文 繁体中文 英文 英语 详略 简洁 详细 系统 编程语言 单位 公制 英制 温度 摄氏度 华氏度 排版 纯文本".split(),
                   ["Language", "Chinese", "Simplified Chinese", "Traditional Chinese", "English", "English language",
                    "Detail", "Concise", "Detailed", "OS", "Programming language", "Units", "Metric", "Imperial",
                    "Temperature", "Celsius", "Fahrenheit", "Formatting", "Plain text"], strict=True))
KEYS = {v: k for k, v in DISPLAY.items()}


def display(value):
    return DISPLAY.get(value, value)


TARGET = "imports/chatgpt.md"


def render(rows, legacy=False):
    if not legacy:
        return TITLE + "\n" + "".join(f"- {display(k)} | {display(v)} | {d} | {end}\n" for k,v,d,end in rows)
    return OLD_TITLE + "\n" + "".join(f"- {k} | {v} | {d} | {end}\n" for k,v,d,end in rows)


def parse(text):
    rows = []
    seen = set()
    legacy = text.startswith(OLD_TITLE + "\n")
    for line in text.splitlines()[1:]:
        key, value, stamp, expires = line[2:].split(" | ")
        if not legacy:
            key, value = KEYS.get(key, key), KEYS.get(value, value)
        if key in seen or value not in VALUES.get(key, ()):
            raise ValueError("Invalid preference fields")
        seen.add(key)
        observed = date.fromisoformat(stamp)
        if observed.isoformat() != stamp or (observed + timedelta(days=TTL.get(key,365))).isoformat() != expires:
            raise ValueError("Invalid preference dates")
        rows.append((key,value,stamp,expires))
    if text != render(rows, legacy):
        raise ValueError("Cannot verify the managed preference file. Check its source")
    return rows


def active_text(text, today):
    rows = [f"{display(k)} preference is {display(v)} (evidence {d}, expires {end})"
            for k,v,d,end in parse(text) if d <= today.isoformat() < end]
    if rows:
        return "[Unverified ChatGPT suggestions. Current user instructions and approved memories take precedence.]\n" + "\n".join(rows)
    return ""
