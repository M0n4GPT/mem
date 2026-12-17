"""Restrict the whole CLI process, independently of Codex's own shell sandbox."""
from contextlib import contextmanager
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from . import config


MAC_PROFILE = """
(version 1)
(deny default)
(allow process-fork process-exec)
(allow signal (target self))
(allow sysctl-read)
(allow mach-lookup
  (global-name "com.apple.system.logger")
  (global-name "com.apple.SystemConfiguration.configd")
  (global-name "com.apple.trustd.agent")
  (global-name "com.apple.dnssd.service"))
(allow file-read-metadata)
(allow file-read*
  (subpath "/System") (subpath "/usr/lib") (subpath "/usr/share")
  (subpath "/bin") (subpath "/usr/bin") (subpath "/dev")
  (subpath "/private/etc/ssl") (literal "/private/etc/hosts")
  (literal "/private/etc/resolv.conf") (literal (param "CLI")))
(allow file-write* (literal "/dev/null") (literal "/dev/tty"))
(allow file-read* file-write* (subpath (param "WORK")) (subpath (param "AUTH")))
(allow network-outbound (remote ip))
"""

CHECK = """
set -eu
test -w "$HOME" && test -w "$CODEX_HOME" || exit 1
for path do
    if ( : < "$path" ) 2>/dev/null; then exit 1; fi
done
test -z "${SSH_AUTH_SOCK-}${GITHUB_TOKEN-}${GH_TOKEN-}${GIT_ASKPASS-}"
"""


def command(exe, work, auth):
    if sys.platform == "darwin":
        args = ["/usr/bin/sandbox-exec", "-D", f"CLI={exe}", "-D", f"WORK={work}",
                "-D", f"AUTH={auth}", "-p", MAC_PROFILE]
        return args, str(exe), work, auth
    if sys.platform != "linux":
        raise ValueError("当前平台没有受支持的隔离方式")
    args = ["/usr/bin/bwrap", "--die-with-parent", "--unshare-all", "--share-net",
            "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp"]
    for path in ("/usr/bin", "/usr/lib", "/usr/lib64", "/usr/share/terminfo",
                 "/bin", "/lib", "/lib64", "/etc/ssl/certs", "/etc/hosts",
                 "/etc/resolv.conf", "/etc/nsswitch.conf", "/etc/passwd",
                 "/etc/group", "/etc/terminfo"):
        if Path(path).exists():
            args += ["--ro-bind", path, path]
    args += ["--ro-bind", str(exe), "/tools/codex", "--bind", str(work), "/work",
             "--bind", str(auth), "/auth", "--chdir", "/work", "--"]
    return args, "/tools/codex", Path("/work"), Path("/auth")


class Sandbox:
    def __init__(self, exe, work, auth):
        self.prefix, self.cli, home, codex = command(exe, work, auth)
        self.work = work
        self.reply = str(home / "reply.md")
        self.env = dict(HOME=str(home), TMPDIR=str(home), CODEX_HOME=str(codex),
                        PATH="/usr/bin:/bin", LANG="en_US.UTF-8", GIT_CONFIG_NOSYSTEM="1",
                        GIT_CONFIG_GLOBAL="/dev/null", GIT_TERMINAL_PROMPT="0",
                        TERM=os.environ.get("TERM", "xterm-256color"))

    def execute(self, args, **kwargs):
        return subprocess.run([*self.prefix, *args], env=self.env, cwd=self.work,
                              text=True, encoding="utf8", errors="replace", **kwargs)

    def probe(self):
        home = Path.home()
        paths = [config.vault() / "INDEX.md", config.config_file(), home / ".gitconfig",
                 home / ".git-credentials", home / ".config/gh/hosts.yml",
                 home / ".ssh/id_ed25519", config.project_root() / ".mem.toml"]
        if not all(p.is_file() for p in paths[:2]):
            raise ValueError("无法验证隔离，缺少 vault 索引或配置")
        try:
            result = self.execute(["/bin/sh", "-c", CHECK, "check", *map(str, paths)],
                                  stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
            if not result.returncode:
                return
        except (OSError, subprocess.TimeoutExpired):
            pass
        raise ValueError("进程隔离未通过，已停止。请检查 bwrap 或 macOS sandbox-exec")


@contextmanager
def isolated(exe):
    auth = config.directory(config.config_file().parent / "codex-home").resolve()
    if auth.stat().st_mode & 0o077:
        raise ValueError("专用 codex-home 目录权限应为 0700")
    with tempfile.TemporaryDirectory(prefix="mem-run-") as tmp:
        work = Path(tmp).resolve()
        for root in (config.vault(), config.project_root()):
            if any(root.is_relative_to(p) for p in ("/bin", "/usr/bin", "/usr/lib", "/lib",
                                                    "/System", "/etc", "/private/etc", "/dev",
                                                    "/usr/share", "/lib64", "/usr/lib64")):
                raise ValueError("拒绝共享系统路径下的项目或 vault")
            for path in (exe, auth, work):
                if path.is_relative_to(root) or root.is_relative_to(path):
                    raise ValueError("程序、临时目录及专用登录目录需与项目和 vault 分离")
        box = Sandbox(exe, work, auth)
        box.probe()
        yield box
