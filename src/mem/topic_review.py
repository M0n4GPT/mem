"""Optional human-reviewed, personal-project topic pointers. No archive data transfer."""
import re
from . import config, gitsync, history_review, review, vault, catalog
from .archive import require

TARGET = "projects/personal.md"
HEADER = "## Past discussion topics (historical clues only)"


def plan(root, topics):
    head = review.clean_head(root)
    require(review.destination(root) == history_review.origin(), "REMOTE")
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
        line = "- Past topic · " + topic
        if "- 历史讨论词 · " + topic not in before.splitlines() and line not in before.splitlines() and line not in extra:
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
        return "No new topics."
    target_url = history_review.origin()
    preview = (f"{target_url} → main/{TARGET}\n"
               "Only these terms will be appended. They enter Git history and model context for the personal project.\n" + addition)
    if not confirm(preview):
        return "Cancelled. No commit or push."
    with gitsync.locked(root):
        require(history_review.origin() == target_url and config.vault() == root and plan(root, topics) == (head, before, addition), "PREVIEW_CHANGED")
        history_review.verify_private()
        review.verify_base(root, head)
        rev = review.commit_changes(root, head, {TARGET:before+addition}, "Add reviewed historical topics")
        if review.destination(root) == target_url:
            result = gitsync.network(root, "push", "--no-follow-tags", "--porcelain",
                                     "origin", f"{rev}:refs/heads/main")
            if result is not None and not result.returncode:
                return "Pushed reviewed topics."
        return "Committed locally " + rev[:12] + ". Remote status unknown. Check both copies before publishing again."
