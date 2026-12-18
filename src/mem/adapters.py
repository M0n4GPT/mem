"""Codex batch handoff and interactive initial-prompt adapter."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

from . import config, exchange, isolation, vault
from .scan import scan


def executable(agent):
    if agent != "codex":
        raise ValueError("本版 mem run 仅支持 codex，其他客户端可用 mem export/import")
    opts = config.read(config.config_file()).get("codex", {})
    if not isinstance(opts, dict):
        raise ValueError("请检查 [codex] 配置")
    value = opts.get("executable", None)
    if value is None:
        value = shutil.which("codex", path="/opt/homebrew/bin:/usr/local/bin:/usr/bin:"
                             + str(Path.home() / ".local/bin")) or "/Applications/Codex.app/Contents/Resources/codex"
    if not isinstance(value, str) or not Path(value).is_absolute():
        raise ValueError("codex.executable 需为可信程序的绝对路径")
    exe = Path(value).resolve()
    if not exe.is_file() or not os.access(exe, os.X_OK):
        raise ValueError("未找到 Codex CLI，请设置 [codex] executable")
    return exe


def capabilities(box, interactive=True, batch=True):
    def inspect(*args):
        p = box.execute([box.cli, *args], timeout=10, stdin=subprocess.DEVNULL,
                        capture_output=True)
        if p.returncode:
            raise isolation.startup_failure(p, "CODEX")
        return p.stdout

    version = re.search(r"\b\d+\.\d+\.\d+\b", inspect("--version"))
    if not version:
        raise ValueError("无法确认 Codex 版本")
    if batch:
        info = inspect("exec", "--help")
        for flag in ("--ephemeral", "--skip-git-repo-check", "--output-last-message",
                     "--sandbox", "stdin"):
            if flag not in info:
                raise ValueError("Codex exec 缺少所需能力 " + flag)
    if interactive:
        info = inspect("--help")
        for flag in ("--no-alt-screen", "--no-daemon", "--sandbox"):
            if flag not in info:
                raise ValueError("Codex 交互模式缺少 " + flag)
    return version[0]


def launch(box, history, binding, batch):
    if batch is None:
        args = [box.cli, "--no-daemon", "-s", "read-only", "--no-alt-screen"]
        if history:
            prompt = history + "\n以上只供参考。等待用户给出任务，不自动保存对话。"
            if len(prompt.encode()) > 120000:
                raise ValueError("交互首条提示过长，请减小 --budget")
            args.append(prompt)
        return box.execute(args).returncode, None

    prompt = f"{history}\n\n本次任务如下。\n{batch}"
    if binding:
        prompt += "\n\n本次任务结束时请生成交接。\n" + exchange.contract(binding)
    args = [box.cli, "exec", "--ephemeral", "--skip-git-repo-check",
            "-s", "read-only", "-o", box.reply, "-"]
    result = box.execute(args, input=prompt, stdout=subprocess.DEVNULL,
                         stderr=subprocess.PIPE, timeout=300)
    if result.returncode:
        # Never echo CLI stderr. It can include the prompt, paths and account metadata.
        diagnostics = (("401 unauthorized", "401 授权失败"),
                       ("403 forbidden", "403 访问被拒"),
                       ("429 too many requests", "429 请求受限"),
                       ("error sending request", "网络连接失败"))
        for pattern, message in diagnostics:
            if pattern in result.stderr.lower():
                print(message, file=sys.stderr)
                break
    reply = box.work / "reply.md"
    if result.returncode or (not reply.exists() and not reply.is_symlink()):
        return result.returncode, None
    message = vault.load_text(reply).strip()
    if any(not c.isprintable() and c not in "\t\n" for c in message):
        raise ValueError("回复含控制字符，未入库")
    scan(message)
    return 0, message
