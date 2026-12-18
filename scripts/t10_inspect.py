"""Offline format inventory. Never extract files or print user-supplied text."""
from collections import Counter
from pathlib import Path
import re
import shlex
import sys
import os
from datetime import datetime, timezone
import zipfile

TYPES = ("CONVERSATIONS", "MEMORIES", "OTHER_JSON", "HTML", "TEXT", "OTHER")
COUNT_LIMIT = 100000


def kind(name):
    base = name.replace("\\", "/").rsplit("/", 1)[-1].lower()
    if re.fullmatch(r"conversations?(?:[-_]\d+)?\.json", base):
        return "CONVERSATIONS"
    if re.fullmatch(r"(?:saved[-_]?)?memor(?:y|ies)(?:[-_]\d+)?\.json", base):
        return "MEMORIES"
    if base.endswith((".json", ".jsonl", ".ndjson")):
        return "OTHER_JSON"
    if base.endswith((".html", ".htm")):
        return "HTML"
    if base.endswith((".md", ".txt", ".markdown")):
        return "TEXT"
    return "OTHER"


def shape(data):
    sample = data.removeprefix(b"\xef\xbb\xbf").lstrip()
    if not sample:
        return "EMPTY_PREFIX"
    if sample[:1] in (b"[", b"{"):
        return "ARRAY" if sample[:1] == b"[" else "OBJECT"
    if sample.lower().startswith((b"<!doctype html", b"<html")):
        return "HTML"
    return "BINARY" if b"\x00" in sample else "TEXT_OR_OTHER"


def inspect(path):
    if path.is_symlink():
        raise ValueError
    counts = Counter()
    sizes = Counter()
    locked = 0

    def add(name, size):
        label = kind(name)
        counts[label] += 1
        sizes[label] += size

    if path.is_dir():
        source = "FOLDER_TOP_LEVEL"
        for i, child in enumerate(path.iterdir()):
            if i >= COUNT_LIMIT:
                raise ValueError
            if not child.is_symlink() and child.is_file():
                add(child.name, child.stat().st_size)
    elif path.is_file():
        if zipfile.is_zipfile(path):
            source = "ZIP"
            with zipfile.ZipFile(path) as z:
                if len(z.infolist()) > COUNT_LIMIT:
                    raise ValueError
                for info in z.infolist():
                    if info.is_dir():
                        continue
                    add(info.filename, info.file_size)
                    locked += int(bool(info.flag_bits & 1))
        elif path.suffix.lower() == ".zip":
            raise ValueError
        else:
            with path.open("rb") as f:
                source = "FILE prefix=" + shape(f.read(4096))
            add(path.name, path.stat().st_size)
    else:
        raise ValueError
    rows = [f"T10-LOCAL source={source} files={sum(counts.values())} encrypted={locked}"]
    for label in TYPES:
        if counts[label]:
            rows.append(f"T10-LOCAL {label} count={counts[label]} MiB={sizes[label]/1048576:.1f}")
    return "\n".join(rows)


def dragged_path(line):
    raw = line.strip()
    if not raw:
        raise ValueError
    if Path(raw).expanduser().exists():
        return Path(raw).expanduser()
    args = shlex.split(raw)
    if len(args) != 1:
        raise ValueError
    return Path(args[0]).expanduser()


def main():
    if "--search" in sys.argv:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
        from mem import history
        print("仅本机查询。结果包含历史原文，可能过期或有误，请勿转发。")
        try:
            query = input("请输入关键词 > ").strip()
            if not query:
                return 0
            print(history.search(query))
            return 0
        except (Exception, KeyboardInterrupt):
            print("无法检索，请检查本机索引是否已建立和关键词长度。")
            return 1
    print("T10 本机检查。不会联网、修改原文件或调用模型。")
    print("请拖入一个导出文件或已解压目录，按回车。仅分享 T10-LOCAL 行，勿分享拖入的路径。")
    try:
        path = dragged_path(input("> "))
        summary = inspect(path)
        print(summary)
        if "--index" in sys.argv:
            if "source=ZIP " not in summary:
                print("T10-LOCAL ERROR=NEED_ZIP")
                return 1
            sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
            from mem import history
            print("将过滤后的用户原话写入本机明文索引，可能含隐私。只处理个人数据，不联网。")
            print("成功后将替换上次索引。请保留原 ZIP。")
            if input("确认本机建立索引？[y/N] ").strip().lower() not in ("y", "yes"):
                return 2
            os.umask(0o077)
            try:
                stats = history.build(path, history.home(), datetime.now(timezone.utc).date())
            except history.ArchiveError as exc:
                print("T10-LOCAL ERROR=" + str(exc))
                return 1
            except Exception as exc:
                print("T10-LOCAL ERROR=INDEX_" + type(exc).__name__)
                return 1
            for keys in (("records","messages","user","branch","saved","missing_dates"),
                         ("filtered","secrets","duplicates","unique"),
                         ("signals","active","expired","conflicts","weak","replaced")):
                print("T10-LOCAL " + " ".join(f"{k}={stats[k]}" for k in keys))
            print("本机索引就绪。未上传任何记录。")
            return 0
    except (EOFError, KeyboardInterrupt):
        return 2
    except (OSError, ValueError, RuntimeError, zipfile.BadZipFile, NotImplementedError, OverflowError):
        print("T10-LOCAL ERROR=UNREADABLE")
        return 1
    print("按文件名及文件头粗分，未验证内容，未导入。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
