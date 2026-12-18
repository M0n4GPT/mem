"""Strict handoff format. The host owns all derived fields."""
from datetime import datetime, timedelta, timezone
import os
import re
import stat
import tempfile

import frontmatter
import yaml

from .config import identifier

UTC = timezone.utc
FIELDS = {"type", "project", "author", "created", "expires", "status"}
AUTO = {"digest", "branch", "git_head"}
HEADINGS = ["Completed", "Pending", "Decisions (with reasons)", "Next step"]
FACTS = "## Facts (auto)"
PROMOTED = "archive/promoted"
REJECTED = "archive/rejected"


def record_directory(root, folder):
    path = root
    for part in folder.split("/"):
        path = path / part
        if path.is_symlink() or (path.exists() and not path.is_dir()):
            raise ValueError("审核路径必须为普通目录")
    return path


def load_text(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("需要普通文件")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_size > 262144:
            raise ValueError("文件类型或大小不合规")
        return f.read(262145).decode("utf-8")


def publish(path, text):
    # A hard link publishes a fully written file without replacing a concurrent writer.
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
        os.link(f.name, path)


def instant(value):
    try:
        dt = datetime.fromisoformat(str(value))
        return (dt if dt.tzinfo else dt.replace(tzinfo=UTC)).astimezone(UTC)
    except (OverflowError, ValueError):
        raise ValueError("日期无效") from None


def parse(raw, *, stored=False, now=None, project=None, author=None):
    match = re.fullmatch(r"---\n(.+?)\n---\n(.+)", raw, re.S)
    if not match or "\x00" in raw or len(match[1]) > 8192:
        raise ValueError("缺少 frontmatter 或正文")
    try:
        tree = yaml.compose(match[1], Loader=yaml.SafeLoader)
        if not isinstance(tree, yaml.MappingNode) or any(
            not isinstance(node, yaml.ScalarNode) for pair in tree.value for node in pair
        ):
            raise ValueError
        data = yaml.safe_load(match[1])
        if len(tree.value) != len(data) or set(data) != FIELDS | (AUTO if stored else set()):
            raise ValueError
    except (ValueError, TypeError, RecursionError, OverflowError, yaml.YAMLError):
        raise ValueError("字段缺失、重复或不合规") from None
    for field, target in (("author", author), ("project", project)):
        if target is not None and target != data[field]:
            raise ValueError("交接身份与绑定不符")
        identifier(data[field])
    if data["type"] != "working" or data["status"] not in ("unverified", "proposed"):
        raise ValueError("只允许未审核的工作交接")
    start, end = instant(data["created"]), instant(data["expires"])
    if not timedelta(0) < end - start <= timedelta(days=7):
        raise ValueError("有效期须在 7 天以内")
    if now is not None and not start <= now < end:
        raise ValueError("不在有效期内")
    content = match[2].strip()
    if not content.startswith("## Completed\n"):
        raise ValueError("正文须从 Completed 开始")
    headings = re.findall(r"^##[ \t]+(.+?)\s*$", content, re.M)
    if headings != HEADINGS + (["Facts (auto)"] if stored else []):
        raise ValueError("标题顺序无效或包含伪造事实区")
    if not re.sub(r"^## .*", "", content.split(FACTS)[0], flags=re.M).strip():
        raise ValueError("正文为空")
    if stored:
        if not re.fullmatch("[0-9a-f]{64}", str(data["digest"])) or (
            data["git_head"] is not None and not re.fullmatch("[0-9a-f]{40}|[0-9a-f]{64}", str(data["git_head"]))
        ) or not isinstance(data["branch"], str):
            raise ValueError("自动字段无效")
    data.update(created=start, expires=end)
    return frontmatter.Post(content, **data)
