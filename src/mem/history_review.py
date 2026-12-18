"""One reviewed batch, no raw messages or exports in Git."""
from datetime import datetime
import difflib
from pathlib import Path
import subprocess

from . import config, gitsync, history, review, vault

REPO = "M0n4GPT/agent-memory"
ORIGIN = "https://github.com/" + REPO + ".git"


def verify_private():
    gh = Path.home() / "MemPersonal/bin/gh"
    def api(*args):
        proc = subprocess.run([gh, "api", "--hostname", "github.com", *args],
                              capture_output=True, text=True, timeout=20)
        return proc.stdout.strip() if not proc.returncode else ""
    if (api("user", "--jq", ".login") != "M0n4GPT" or
        api("repos/" + REPO, "--jq",
            'if .private and .visibility=="private" and .permissions.push and .default_branch=="main" then .full_name else "" end') != REPO):
        raise ValueError("无法确认账号、私有属性或权限，停止发布")


def plan(root, omit, clear):
    if set(omit) - history.VALUES.keys():
        raise ValueError("未知的排除类别")
    head = review.clean_head(root)
    if review.destination(root) != ORIGIN:
        raise ValueError("仅支持指定个人私库的 HTTPS 地址")
    folder = vault.record_directory(root, "imports")
    path = folder / "chatgpt.md"
    if path.is_symlink():
        raise ValueError("拒绝符号链接")
    before = vault.load_text(path) if path.exists() else ""
    review.tracked(root, history.TARGET, before if path.exists() else None)
    if path.exists() and not before:
        raise ValueError("现有文件不属于受管快照")
    old = history.parse(before) if before else []
    if clear:
        rows = []
    else:
        db = history.read_db()
        try:
            rows, _ = history.snapshot(db, datetime.now(vault.UTC).date())
        finally:
            db.close()
        rows = [row for row in rows if row[0] not in omit]
        previous = {key: day for key,_,day,_ in old}
        if any(stamp < previous.get(k, "") for k,_,stamp,_ in rows):
            raise ValueError("存在比已发布偏好更早的证据，请使用更新的导出或排除该类别")
        if not rows:
            raise ValueError("没有符合条件的候选，未修改现有版本")
    after = history.render(rows)
    history.parse(after)
    return head, before, after


def publish(omit, clear, confirm):
    root = config.vault()
    with gitsync.locked(root):
        head, before, after = plan(root, omit, clear)
    if before == after or (not before and clear):
        return "没有变化"
    diff = "".join(difflib.unified_diff(before.splitlines(True), after.splitlines(True),
                                        "当前", "本次", n=10))
    preview = (f"{ORIGIN} → main/{history.TARGET}\n整批替换此文件。缺失和排除的类别会从当前版本移除。"
               "\n格式为类别 | 值 | 证据日期 | 到期日。Git 会保留历史。\n" + diff)
    if not confirm(preview):
        return "已取消，未写入或推送"
    with gitsync.locked(root):
        if config.vault()!=root or plan(root, omit, clear)!=(head, before, after):
            raise ValueError("预览后状态已改变，请重新确认")
        verify_private()
        review.verify_base(root, head)
        revision = review.commit_changes(root, head, {history.TARGET: after}, "Update personal preference snapshot")
        if review.destination(root)==ORIGIN:
            push = gitsync.network(root, "push", "--no-follow-tags", "--porcelain",
                                   "origin", f"{revision}:refs/heads/main")
            if push is not None and not push.returncode:
                return "已推送偏好快照 " + revision[:12]
        raise ValueError(f"已在本机提交 {revision[:12]}，推送未确认。请按审核指南核对，勿重复发布")
