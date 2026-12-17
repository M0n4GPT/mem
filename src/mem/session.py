"""One host writer per checkout. Never keep the vault lock during model calls."""
from contextlib import contextmanager
import fcntl
import os
import stat

from . import config


def project_info(expected=None):
    project = config.project_root()
    root = config.vault()
    if project.is_relative_to(root) or root.is_relative_to(project):
        raise ValueError("项目与 vault 必须分离")
    binding = config.identifier(config.read(project / ".mem.toml")["project"])
    if expected is not None and binding != expected:
        raise ValueError("项目与本地绑定不符")
    if config.git(project, "ls-files", "--", ".mem", ".mem.toml").stdout:
        raise ValueError("项目已跟踪记忆文件")
    for path in (".mem.toml", ".mem/outbox/handoff.md", ".mem/rejected/test.md"):
        if config.git(project, "check-ignore", "-q", "--", path, check=False).returncode:
            raise ValueError("项目忽略规则失效，请检查 mem link")
    local = config.directory(project / ".mem")
    outbox = config.directory(local / "outbox")
    if not os.access(outbox, os.W_OK | os.X_OK):
        raise ValueError("outbox 不可写")
    return binding, outbox


@contextmanager
def checkout(expected=None, *, recover=False):
    binding, outbox = project_info(expected)
    fd = os.open(outbox.parent / "session.lock",
                 os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            raise ValueError("会话锁文件不安全")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("项目已有会话运行中") from None
        if not recover and any(outbox.iterdir()):
            raise ValueError("outbox 有遗留文件，请先检查并用 mem ingest 恢复")
        yield binding
    finally:
        os.close(fd)
