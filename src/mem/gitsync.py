"""Serialize local writers. Authorize new inbox blobs, never all changes."""
import fcntl
import hashlib
import re
import subprocess
from contextlib import contextmanager
from .config import directory, git
from .vault import load_text

NAME = re.compile(r"inbox/[0-9]{8}T[0-9]{6}Z-[a-zA-Z0-9_-]+-[a-f0-9]{16}\.md")
BLOCK = "发现未授权改动，已停止自动同步"
LOCAL = "已保存到本地，远端不可达或访问被拒，请检查网络和权限后运行 mem sync"


@contextmanager
def locked(root):
    with (root / ".git/mem.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def receipt(root, name):
    if not NAME.fullmatch(name):
        raise ValueError(BLOCK)
    return directory(root / ".git/mem-receipts") / name.split("/")[1]


def authorize(root, name, text):
    """Called under the vault lock after ingest validation, before publishing."""
    stamp = receipt(root, name)
    expected = hashlib.sha256(text.encode()).hexdigest()
    if stamp.exists() and stamp.read_text() != expected:
        raise ValueError(BLOCK)
    stamp.write_text(expected)


def verify(root, name, text):
    stamp = receipt(root, name)
    if not stamp.is_file() or stamp.read_text() != hashlib.sha256(text.encode()).hexdigest():
        raise ValueError(BLOCK)


def commit_pending(root):
    if any((root / ".git" / n).exists() for n in ("rebase-apply", "rebase-merge", "MERGE_HEAD")):
        raise ValueError(f"存在未完成的合并或变基，请在 {root} 处理")
    directory(root / "inbox")
    changes = git(root, "status", "--porcelain=v1", "-z", "-uall").stdout
    names = []
    for line in changes.split("\0"):
        if not line:
            continue
        if line[:3] not in ("?? ", "A  "):
            raise ValueError(BLOCK)
        name = line[3:]
        receipt(root, name)
        verify(root, name, load_text(root / name))
        names.append(name)
    if names:
        git(root, "add", "--", *names)
        staged = git(root, "diff", "--cached", "--name-only", "-z").stdout
        if set(staged.rstrip("\0").split("\0")) != set(names):
            raise ValueError(BLOCK)
        git(root, "-c", "user.name=mem", "-c", "user.email=mem@localhost", "commit", "-qm", "Append verified inbox files", "--", *names)


def check_history(root, base, bootstrap):
    head = git(root, "rev-parse", "HEAD").stdout.strip()
    commits = git(root, "rev-list", head, *([f"^{base}"] if base else [])).stdout.split()
    for rev in commits:
        parents = git(root, "show", "-s", "--format=%P", rev).stdout.split()
        if not parents and bootstrap and not base:
            paths = git(root, "ls-tree", "-r", "--name-only", rev).stdout.splitlines()
            if paths == ["INDEX.md", "profile.md"] and all(
                git(root, "show", f"{rev}:{name}.md").stdout == f"# {name}\n"
                for name in ("INDEX", "profile")
            ):
                continue
        if len(parents) != 1:
            raise ValueError("首次同步空仓库请用 mem sync --bootstrap，其他历史需人工检查")
        for line in git(root, "diff-tree", "--no-commit-id", "-r", "--name-status", rev).stdout.splitlines():
            if not line.startswith("A\t"):
                raise ValueError(BLOCK)
            name = line[2:]
            receipt(root, name)
            if not git(root, "ls-tree", rev, "--", name).stdout.startswith("100644 "):
                raise ValueError(BLOCK)
            verify(root, name, git(root, "show", f"{rev}:{name}").stdout)

    return head


def network(root, *args):
    try:
        return git(root, *args, check=False)
    except subprocess.TimeoutExpired:
        return None


def sync_locked(root, bootstrap=False):
    commit_pending(root)
    if "origin" not in git(root, "remote").stdout.split():
        return "已保存到本地，未配置 origin"
    if git(root, "branch", "--show-current").stdout.strip() != "main":
        raise ValueError("仅同步 main 分支")
    for _ in range(4):
        refs = network(root, "ls-remote", "--heads", "origin")
        if refs is None or refs.returncode:
            return LOCAL
        base = next((line.split()[0] for line in refs.stdout.splitlines()
                     if line.endswith("\trefs/heads/main")), None)
        if not base and refs.stdout:
            raise ValueError("远端已有其他分支但无 main，请人工核对")
        if base:
            fetch = network(root, "fetch", "--no-tags", "origin", "main")
            if fetch is None or fetch.returncode:
                return LOCAL
            base = git(root, "rev-parse", "FETCH_HEAD").stdout.strip()
            if git(root, "merge-base", "HEAD", base, check=False).returncode:
                raise ValueError("远端历史无共同祖先，请单独克隆并核对")
            check_history(root, base, False)
            pull = network(root, "pull", "--rebase", "--no-autostash", "origin", "main")
            if pull is None or pull.returncode:
                if git(root, "ls-files", "-u").stdout:
                    raise ValueError(f"变基冲突，请在 {root} 查看 git status，解决后继续或中止变基")
                raise ValueError(f"拉取或变基未完成，请检查 {root}，本地提交已保留")
            base = git(root, "rev-parse", "FETCH_HEAD").stdout.strip()
        head = check_history(root, base, bootstrap)
        if head == base:
            return "已同步"
        push = network(root, "push", "--porcelain", "origin", f"{head}:refs/heads/main")
        if push is None:
            return LOCAL
        if not push.returncode:
            return "已同步"
        if not any(reason in push.stdout + push.stderr for reason in
                   ("non-fast-forward", "fetch first", "cannot lock ref")):
            return LOCAL
    raise ValueError("远端持续变化，已重试 3 次，本地提交保留")


def sync(bootstrap=False):
    from .config import vault
    root = vault()
    with locked(root):
        return sync_locked(root, bootstrap)
