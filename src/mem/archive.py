"""Exact local ZIP snapshots with replayable, content-free source ledgers."""
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import zipfile

from . import history

Error = history.ArchiveError
FORMAT = "t10-source-1"
HEX = re.compile("[a-f0-9]{64}")


def require(ok, code):
    if not ok:
        raise Error(code)


def directory(path, *, create=True):
    require(path.resolve() == path and not path.is_symlink(), "PATH")
    for folder in (path, *path.parents):
        marker = folder / ".git"
        require(not (marker.is_symlink() or marker.is_file() or (marker / "HEAD").exists()), "GIT_PATH")
    if create:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.stat()
    require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid()
            and not info.st_mode & 0o077, "PERMISSIONS")
    return path


def root():
    return directory(directory(history.home()) / "archives")


@contextmanager
def locked(folder):
    fd = os.open(folder / ".lock", os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        require(stat.S_ISREG(os.fstat(fd).st_mode), "LOCK")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


@contextmanager
def reader(path, private=True):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
        info = os.fstat(f.fileno())
        require(stat.S_ISREG(info.st_mode), "REGULAR_FILE")
        if private:
            require(info.st_uid == os.getuid() and info.st_nlink == 1
                    and not info.st_mode & 0o077, "PERMISSIONS")
        yield f


def transfer(src, dst=None):
    h = hashlib.sha256()
    while chunk := src.read(1024 * 1024):
        h.update(chunk)
        if dst is not None:
            dst.write(chunk)
    return h.hexdigest()


def encode(obj):
    return (json.dumps(obj, ensure_ascii=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def digest(obj):
    return hashlib.sha256(encode(obj)).hexdigest()


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "DUPLICATE_JSON_KEY")
    return obj


def mapping(obj):
    return obj if isinstance(obj, dict) else {}


def chain(item, nodes):
    current = item.get("current_node")
    seen = set()
    while isinstance(current, str) and current in nodes and current not in seen:
        seen.add(current)
        current = mapping(nodes[current]).get("parent", False)
    return seen if seen and current is None else None


@dataclass(frozen=True)
class Entry:
    ref: str
    record: str
    parent: str | None
    role: str
    branch: str
    hidden: bool
    day: str
    text: str
    raw: str
    mixed: bool
    visible: bool = False

    def metadata(self):
        return ["node", self.ref, self.record, self.parent, self.role, self.branch, self.hidden,
                self.day, len(self.text), digest(self.text), self.raw, self.mixed, self.visible]

    @property
    def user_text(self):
        return self.role == "user" and not self.hidden and bool(self.text.strip())


def entries(record, item, saved):
    obj = mapping(item)
    if saved:
        text = item if isinstance(item, str) else obj.get("text") or obj.get("memory") or obj.get("content")
        yield Entry(record+".1", record, None, "saved", "saved", False,
                    history.day(obj.get("create_time") or obj.get("created_at")),
                    text if isinstance(text, str) else "", digest(item), False)
        return
    nodes = mapping(obj.get("mapping"))
    live = chain(obj, nodes)
    ids = {k: f"{record}.{i}" for i, k in enumerate(nodes, 1)}
    for key, raw in nodes.items():
        node = mapping(raw)
        parent = node.get("parent")
        msg = mapping(node.get("message"))
        role = mapping(msg.get("author")).get("role")
        if role not in ("user", "assistant", "system", "tool", "developer"):
            role = "other" if msg else "empty"
        meta = mapping(msg.get("metadata"))
        hidden = bool(meta.get("is_visually_hidden_from_conversation"))
        visible = (role in ("user", "assistant") and not hidden
                   and isinstance(msg.get("metadata", {}), dict)
                   and msg.get("recipient") in (None, "all")
                   and msg.get("channel") in (None, "final")
                   and meta.get("channel") in (None, "final")
                   and msg.get("status") in (None, "finished_successfully")
                   and not any(meta.get(flag) for flag in (
                       "is_hidden", "is_user_system_message", "is_system_message",
                       "is_thought", "is_reasoning", "is_visually_hidden_from_conversation")))
        body = mapping(msg.get("content"))
        parts = body.get("parts") if body.get("content_type") in ("text", "multimodal_text") else None
        parts = parts if isinstance(parts, list) else []
        strings = [p for p in parts if isinstance(p, str)]
        branch = "unknown" if live is None else ("main" if key in live else "branch")
        yield Entry(ids[key], record, ids.get(parent) if isinstance(parent, str) else None,
                    role, branch, hidden, history.day(msg.get("create_time")),
                    "\n".join(strings), digest([key, raw]), len(parts) != len(strings), visible)


def kind(member):
    match = history.MEMBER.fullmatch(member.filename.replace("\\", "/").split("/")[-1])
    if not match or member.is_dir():
        return "opaque"
    return "chat" if match[1].lower().startswith("conversation") else "saved"


def walk(src, emit, visitor=None):
    counts = Counter()
    with zipfile.ZipFile(src) as z:
        members = z.infolist()
        selected = [m for m in members if kind(m) != "opaque"]
        require(0 < len(selected) <= 1000 and len(members) <= 100000
                and sum(m.file_size for m in selected) <= 2 * 1024**3, "MEMBERS")
        for n, member in enumerate(members, 1):
            category = kind(member)
            emit(["member", n, category, member.file_size, member.CRC, digest(member.filename)])
            counts["members"] += 1
            if category == "opaque":
                counts["opaque"] += 1
                continue
            require(not member.flag_bits & 1, "ENCRYPTED")
            with z.open(member) as stream:
                decoder = json.JSONDecoder(object_pairs_hook=unique)
                for i, item in enumerate(history.records(stream, decoder=decoder), 1):
                    record = f"{n}.{i}"
                    emit(["record", record, digest(item)])
                    counts["records"] += 1
                    if category == "chat" and not mapping(mapping(item).get("mapping")):
                        counts["unmapped"] += 1
                    for entry in entries(record, item, category == "saved"):
                        emit(entry.metadata())
                        counts["nodes"] += 1
                        counts["role_" + entry.role] += 1
                        if entry.hidden:
                            counts["hidden"] += 1
                        if entry.mixed:
                            counts["mixed"] += 1
                        if not entry.text.strip():
                            counts["no_text"] += 1
                        elif entry.user_text:
                            counts[entry.branch] += 1
                            counts["user"] += 1
                            if not entry.day:
                                counts["undated"] += 1
                        elif entry.role == "saved":
                            counts["saved"] += 1
                        if visitor is not None:
                            visitor(entry)
    require(counts["records"] > 0, "NO_RECORDS")
    emit(["end", sorted(counts.items())])
    return counts


def verify(folder, visitor=None):
    directory(folder, create=False)
    require(HEX.fullmatch(folder.name), "ARCHIVE_ID")
    with reader(folder / "source.zip") as src, reader(folder / "ledger.jsonl") as ledger:
        require(transfer(src) == folder.name, "ZIP_CHANGED")
        src.seek(0)

        def compare(row):
            line = encode(row)
            require(ledger.read(len(line)) == line, "LEDGER_MISMATCH")

        compare([FORMAT, folder.name])
        counts = walk(src, compare, visitor)
        require(not ledger.read(1), "LEDGER_TRAILING")
    return counts


def store(path, visitor=None):
    home = root()
    with locked(home), reader(path, private=False) as src:
        before = os.fstat(src.fileno())
        key = transfer(src)
        dest = home / key
        if dest.exists() or dest.is_symlink():
            return dest, verify(dest, visitor), False
        with tempfile.TemporaryDirectory(dir=home) as tmp:
            stage = directory(Path(tmp) / key)
            source = stage / "source.zip"
            ledger = stage / "ledger.jsonl"
            src.seek(0)
            with source.open("xb") as out:
                os.fchmod(out.fileno(), 0o600)
                require(transfer(src, out) == key, "SOURCE_CHANGED")
                out.flush()
                os.fsync(out.fileno())
            after = os.fstat(src.fileno())
            require(before.st_size == after.st_size and before.st_mtime_ns == after.st_mtime_ns,
                    "SOURCE_CHANGED")
            with reader(source) as copy, ledger.open("xb") as out:
                os.fchmod(out.fileno(), 0o600)
                out.write(encode([FORMAT, key]))
                walk(copy, lambda row: out.write(encode(row)))
                out.flush()
                os.fsync(out.fileno())
            counts = verify(stage, visitor)
            stage.rename(dest)
            return dest, counts, True
