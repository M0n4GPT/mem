"""Human review of committed handoffs. Never accept paths as record IDs."""
from dataclasses import dataclass
from datetime import datetime
import hashlib
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from frontmatter import Post

from . import config, gitsync, vault
from .config import git
from .scan import scan

INBOX = "inbox"


def safe_text(text):
    scan(text)
    if any(not c.isprintable() and c not in "\n\t\u3000\xa0" for c in text):
        raise ValueError("记录含不可显示的控制字符")
    return text


def entries(root, folder):
    path = vault.record_directory(root, folder)
    for entry in path.glob("*.md"):
        if not gitsync.NAME.fullmatch("inbox/" + entry.name):
            raise ValueError("交接文件名无效")
        yield entry


@dataclass(frozen=True)
class Record:
    path: Path
    raw: str
    post: Post

    @property
    def key(self):
        return self.path.stem

    def summary(self, root):
        p = self.post
        now = datetime.now(vault.UTC)
        age = "已过期" if p["expires"] <= now else "有效" if p["created"] <= now else "尚未生效"
        return (f"{self.key} | {p['project']} | {p['author']} | {p['status']} | "
                f"{p['created'].isoformat()} → {p['expires'].isoformat()} | "
                f"{age} | {self.path.parent.relative_to(root)}")


def read_record(path):
    raw = safe_text(vault.load_text(path))
    post = vault.parse(raw, stored=True)
    stamp = post["created"].strftime("%Y%m%dT%H%M%SZ")
    if path.stem != f"{stamp}-{post['author']}-{str(post['digest'])[:16]}":
        raise ValueError("记录 ID 与元数据不匹配")
    return Record(path, raw, post)


def resolve(root, key):
    if not re.fullmatch("[a-zA-Z0-9_-]+", key):
        raise ValueError("无效的交接 ID")
    paths = [p for folder in (INBOX, vault.PROMOTED, vault.REJECTED) for p in entries(root, folder)
             if p.stem.startswith(key) or p.stem[-16:].startswith(key)]
    if not paths:
        raise ValueError("未找到该交接")
    if len(paths) != 1:
        raise ValueError("交接 ID 有歧义，请输入完整 ID")
    return read_record(paths[0])


def inbox(project=None):
    if project is not None:
        config.identifier(project)
    root = config.vault()
    with gitsync.locked(root):
        records = [read_record(p) for p in entries(root, INBOX)]
        records.sort(key=lambda r: (r.post["created"], r.key), reverse=True)
        return "\n".join(r.summary(root) for r in records
                         if project is None or project == r.post["project"]) or "没有待审核交接"


def show(key):
    root = config.vault()
    with gitsync.locked(root):
        r = resolve(root, key)
        return f"{r.summary(root)}\n\n{r.raw}"


def clean_head(root):
    pending = ("rebase-apply", "rebase-merge", "MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD")
    if (git(root, "branch", "--show-current").stdout.strip() != "main"
            or any((root / ".git" / n).exists() for n in pending)
            or git(root, "status", "--porcelain", "-uall").stdout):
        raise ValueError("请先检查 vault 的 git status，审核需要干净的 main 分支")
    return git(root, "rev-parse", "HEAD").stdout.strip()


def tracked(root, name, text):
    # Reject ignored files, aliases on case-insensitive filesystems and filter conversions.
    info = git(root, "ls-tree", "HEAD", "--", name).stdout
    if text is None:
        if info:
            raise ValueError("目标文件缺失")
        return
    blob = git(root, "hash-object", "--stdin", stdin=text).stdout.strip()
    if info != f"100644 blob {blob}\t{name}\n":
        raise ValueError("审核文件必须与已提交的普通文件完全一致")


@dataclass(frozen=True)
class Plan:
    head: str
    source: str
    archive: str
    raw: str
    summary: str
    target: str | None
    before: str
    addition: str

    def preview(self):
        digest = hashlib.sha256(self.raw.encode()).hexdigest()
        lines = [self.summary, f"SHA-256 {digest}", f"{self.source} → {self.archive}"]
        if self.target:
            if self.target == "profile.md":
                lines.append("注意，profile.md 会加载到所有项目。")
            lines += [f"追加至 {self.target}", "以下是将写入的内容",
                      *("+" + line for line in self.addition.splitlines())]
        else:
            lines += ["拒绝此交接，保留原文归档，正式记忆不变", self.raw]
        return "\n".join(lines)


def prepare(root, key, target):
    head = clean_head(root)
    r = resolve(root, key)
    if r.path.parent != root / INBOX:
        raise ValueError("此记录已归档，不可重复审核")
    source = str(r.path.relative_to(root))
    tracked(root, source, r.raw)
    folder = vault.PROMOTED if target is not None else vault.REJECTED
    archive = f"{folder}/{r.path.name}"
    tracked(root, archive, None)
    before = addition = ""
    if target is not None:
        p = r.post
        if target not in ("profile.md", f"projects/{p['project']}.md"):
            raise ValueError("仅可追加至 profile.md 或该记录所属的 projects/<项目ID>.md")
        dest = root / target
        if dest.parent.is_symlink() or dest.is_symlink():
            raise ValueError("正式记忆路径不能是符号链接")
        if dest.exists():
            before = safe_text(vault.load_text(dest))
        tracked(root, target, before if dest.exists() else None)
        if r.key in before:
            raise ValueError("该来源已写入正式记忆")
        body, marker, _ = r.post.content.rpartition("\n" + vault.FACTS + "\n")
        if not marker:
            raise ValueError("不能识别事实区")
        prefix = "\n\n" if before and not before.endswith("\n") else "\n" if before else ""
        addition = (prefix + f"## {p['created'].date()} · {p['project']} · {p['author']}\n"
                    f"来源 [{r.key}]({'' if target == 'profile.md' else '../'}{archive})\n\n"
                    + re.sub(r"^## ", "### ", body.rstrip(), flags=re.M) + "\n")
        safe_text(before + addition)
        if len((before + addition).encode()) > 262144:
            raise ValueError("追加后正式记忆超过 256 KiB")
    return Plan(head, source, archive, r.raw, r.summary(root), target, before, addition)


def commit(root, plan):
    """Construct only the reviewed tree. A failed build leaves the real index untouched."""
    additions = {plan.archive: plan.raw}
    if plan.target:
        additions[plan.target] = plan.before + plan.addition
    action = "Promote" if plan.target else "Reject"
    return commit_changes(root, plan.head, additions, f"{action} {plan.source}", plan.source)


def commit_changes(root, head, additions, message, remove=None):
    with TemporaryDirectory(dir=root / ".git") as temp:
        index = Path(temp) / "index"
        git(root, "read-tree", head, index=index)
        if remove:
            git(root, "update-index", "--force-remove", "--", remove, index=index)
        for name, data in additions.items():
            blob = git(root, "hash-object", "-w", "--stdin", stdin=data).stdout.strip()
            git(root, "update-index", "--add", "--cacheinfo", "100644", blob, name, index=index)
        tree = git(root, "write-tree", index=index).stdout.strip()
        revision = git(root, "-c", "user.name=mem", "-c", "user.email=mem@localhost",
                       "commit-tree", tree, "-p", head,
                       "-m", message).stdout.strip()

    if clean_head(root) != head:
        raise ValueError("审核期间 HEAD 已变化，请重新预览")
    git(root, "merge", "--ff-only", "--no-edit", revision)
    if clean_head(root) != revision:
        raise ValueError("本地审核提交后状态异常，请检查 vault，未推送")
    return revision


def destination(root):
    """Only a single, unambiguous origin can be offered for review."""
    if "origin" not in git(root, "remote").stdout.split():
        return None
    fetch = git(root, "remote", "get-url", "--all", "origin").stdout.splitlines()
    push = git(root, "remote", "get-url", "--push", "--all", "origin").stdout.splitlines()
    if len(push) != 1 or push != fetch or not push[0]:
        raise ValueError("请先核对 origin 的读写地址，或使用 --local")
    url = push[0]
    if (re.search(r"(?i)^[a-z][a-z0-9+.-]*://[^/]*@", url)
            and not re.match(r"^ssh://git@", url)) or "?" in url or "#" in url:
        raise ValueError("远端地址可能包含凭据，拒绝显示或推送")
    return safe_text(url)


def verify_base(root, head):
    refs = gitsync.network(root, "ls-remote", "--heads", "origin", "refs/heads/main")
    if refs is None or refs.returncode:
        raise ValueError("无法核对远端，未提交。可稍后重试或用 --local 仅提交本地")
    if refs.stdout.strip() != f"{head}\trefs/heads/main":
        raise ValueError("本地与远端 main 不一致，未提交。请先检查并同步后重新审核")


def decide(key, target, local, confirm):
    root = config.vault()
    with gitsync.locked(root):
        plan = prepare(root, key, target)
        remote = None if local else destination(root)
    action = f"提交并推送至 origin/main（{remote}）" if remote else "仅提交至本地 main，不推送"
    if not confirm(plan.preview(), action):
        return "已取消，未修改记忆"

    with gitsync.locked(root):
        if config.vault() != root or (not local and destination(root) != remote):
            raise ValueError("配置或远端已变化，请重新预览")
        if remote:
            verify_base(root, plan.head)
        if prepare(root, key, target) != plan:
            raise ValueError("交接、目标或提交已变化，请重新预览")
        revision = commit(root, plan)
        result = f"已归档至 {plan.archive}，本地提交 {revision[:12]}"
        if not remote:
            return result + "，未推送。自动同步不会代推审核提交"
        if destination(root) == remote:
            push = gitsync.network(root, "push", "--no-follow-tags", "--porcelain",
                                   "origin", f"{revision}:refs/heads/main")
            if push is not None and not push.returncode:
                return result + "，已推送至 origin/main"
        raise ValueError(result + "，推送未确认。请在 vault 核对 git fetch origin 和 "
                         "git log --oneline origin/main..main，确认后手动推送，勿重复审核")
