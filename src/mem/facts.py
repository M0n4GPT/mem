"""Project metadata only. Do not run project hooks or external diffs."""
import json
from .config import git


def info(root, *args):
    return git(root, "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null",
               *args, check=False)


def collect(root):
    inside = info(root, "rev-parse", "--is-inside-work-tree").stdout.strip()
    if inside != "true":
        return None, "unknown", "非 Git 项目，无法采集"
    head = info(root, "rev-parse", "--verify", "HEAD").stdout.strip() or None
    branch = info(root, "symbolic-ref", "--short", "-q", "HEAD").stdout.strip() or "detached HEAD"
    status = info(root, "status", "--porcelain", "--no-renames", "-uall", "--",
                  ".", ":(exclude).mem", ":(exclude).mem.toml")
    log = info(root, "log", "-5", "--no-show-signature", "--format=%h %s") if head else None
    facts = {
        "HEAD": head or "空仓库",
        "branch": branch,
        "shallow": info(root, "rev-parse", "--is-shallow-repository").stdout.strip(),
        "changes": status.stdout.splitlines() if not status.returncode else "不可用",
        "recent": log.stdout.splitlines() if log and not log.returncode else [],
    }
    return head, branch, json.dumps(facts, ensure_ascii=False, indent=2)


def compare(root, old):
    if not old:
        return "无交接 HEAD"
    current = info(root, "rev-parse", "--verify", "HEAD").stdout.strip()
    if old == current:
        return "HEAD 一致"
    if not current or info(root, "cat-file", "-e", f"{old}^{{commit}}").returncode:
        return "提交缺失或浅克隆，无法比较"
    if not info(root, "merge-base", "--is-ancestor", old, current).returncode:
        count = info(root, "rev-list", "--count", f"{old}..{current}").stdout.strip()
        if count.isdigit():
            return f"交接后已有 {count} 个新提交"
    if not info(root, "merge-base", "--is-ancestor", current, old).returncode:
        return "HEAD 已回退"
    return "提交已分叉或历史不完整"
