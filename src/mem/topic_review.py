"""Optional human-reviewed, personal-project topic pointers. No archive data transfer."""
import re
from . import config, gitsync, history_review, review, vault, catalog
from .archive import require

TARGET = "projects/personal.md"
HEADER = "## 已讨论主题（仅作历史线索，不代表当前偏好）"


def plan(root, topics):
    head = review.clean_head(root)
    require(review.destination(root) == history_review.ORIGIN, "REMOTE")
    target = vault.record_directory(root, "projects") / "personal.md"
    require(not target.is_symlink(), "PATH")
    before = review.safe_text(vault.load_text(target)) if target.exists() else None
    review.tracked(root, TARGET, before)
    before = before or ""
    require(0 < len(topics) <= 50, "COUNT")
    extra = []
    for topic in topics:
        require(re.fullmatch(r"[\u4e00-\u9fffA-Za-z0-9 ]{2,12}", topic)
                and not catalog.PRIVATE.search(topic) and not catalog.SENSITIVE.search(topic)
                and not catalog.INSTRUCTION.search(topic), "TOPIC")
        line = "- 历史讨论词 · " + topic
        if line not in before.splitlines() and line not in extra:
            extra.append(line)
    if not extra:
        return head, before, ""
    addition = ("\n\n" if before else "") + HEADER + "\n\n" + "\n".join(extra) + "\n"
    review.safe_text(addition)
    require(len((before+addition).encode()) <= 262144, "SIZE")
    return head, before, addition


def publish(topics, confirm):
    root = config.vault()
    with gitsync.locked(root):
        head, before, addition = plan(root, topics)
    if not addition:
        return "没有新主题。"
    preview = (f"{history_review.ORIGIN} → main/{TARGET}\n"
               "只追加以下主题词。会进入 Git 历史并随 personal 项目上下文提供给模型。\n" + addition)
    if not confirm(preview):
        return "已取消，没有提交或推送。"
    with gitsync.locked(root):
        require(config.vault() == root and plan(root, topics) == (head, before, addition), "PREVIEW_CHANGED")
        history_review.verify_private()
        review.verify_base(root, head)
        rev = review.commit_changes(root, head, {TARGET:before+addition}, "Add reviewed historical topics")
        if review.destination(root) == history_review.ORIGIN:
            result = gitsync.network(root, "push", "--no-follow-tags", "--porcelain",
                                     "origin", f"{rev}:refs/heads/main")
            if result is not None and not result.returncode:
                return "已推送审核过的主题词。"
        return "已本地提交 " + rev[:12] + "，远端状态未确认。请核对本地与远端，不要重复发布。"
