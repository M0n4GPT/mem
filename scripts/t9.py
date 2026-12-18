"""T9 relay on disposable clones. Never use a user's vault, project or Git remote."""
import argparse
from dataclasses import dataclass
import json
import os
import re
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile

from mem import adapters, diagnostics, exchange, isolation, netcheck, vault
from mem.isolation import ERRORS, Sandbox

PROJECT = "relay"
FIELDS = vault.HEADINGS
CLIENTS = ("chatgpt", "gemini", "claude", "doubao")
MEM = Path(sys.prefix) / "bin/mem"


class CheckFailed(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise CheckFailed(message)


def handoff(values):
    return (exchange.header(PROJECT) + "\n" +
            "".join(f"## {key}\n{value}\n" for key, value in zip(FIELDS, values, strict=True))
            + exchange.END)


def values_from(body):
    lines = [line.strip() for line in body.splitlines() if line.strip()]
    require(len(lines) == 8 and lines[::2] == ["## " + k for k in FIELDS],
            "交接正文应有四个标题，每段恰好一行")
    return tuple(lines[1::2])


def validate_app(reply, expected):
    lines = reply.strip().splitlines()
    require(len(lines) >= 2 and lines[0] == exchange.header(PROJECT) and lines[-1] == exchange.END,
            "缺少交接首尾标记。请复制完整 Markdown 原文，不含代码围栏")
    values = values_from("\n".join(lines[1:-1]))
    require(values == expected, "App 回复与本轮进度、待办、来源 HEAD 或下一步不匹配，未导入")
    return handoff(values)


def token():
    return secrets.token_hex(8)


@dataclass
class Machine:
    home: Path

    def __post_init__(self):
        self.home.mkdir(mode=0o700)
        # Codex refuses to create helper binaries inside its own TMPDIR.
        scratch = self.home / "tmp"
        scratch.mkdir(mode=0o700)
        self.project = self.home / "project"
        self.repo = self.home / "vault"
        self.env = dict(HOME=str(self.home), PATH="/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin",
                        GIT_ALLOW_PROTOCOL="file", GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0",
                        GIT_AUTHOR_NAME="T9", GIT_AUTHOR_EMAIL="demo@localhost",
                        GIT_COMMITTER_NAME="T9", GIT_COMMITTER_EMAIL="demo@localhost",
                        LANG="en_US.UTF-8", PYTHONUTF8="1", TMPDIR=str(scratch))

    def git(self, cwd, *args):
        p = subprocess.run(["git", *args], env=self.env, cwd=cwd, text=True,
                           capture_output=True, timeout=30)
        require(not p.returncode, f"合成仓库 Git {args[0]} 失败")
        return p.stdout.strip()

    def mem(self, *args, task=None):
        p = subprocess.run([MEM, *args], cwd=self.project, env=self.env, input=task,
                           text=True, encoding="utf8", capture_output=True, timeout=390)
        if p.returncode:
            hints = ("进程隔离未通过", "隔离环境内无法执行", "缺少所需能力", "无法确认 Codex 版本",
                     "交接标识", "交接结束标记", "交接正文格式", "疑似凭据", "超时", "401",
                     "403", "429", "网络连接失败", "Codex 退出码", "预算太小", "同步失败")
            reason = next((s for s in hints if s in p.stderr), "请检查安装、登录和网络")
            diagnostic = diagnostics.from_report(p.stderr)
            if diagnostic:
                reason = diagnostic
            isolation = re.search(r"ISO-([A-Z]+) [^\n）]+", p.stderr)
            if isolation and isolation[1] in ERRORS:
                details = re.findall(
                    r"\b(?:phase=(?:LAUNCHER|RUNTIME|NATIVE|BASH|SH|CODEX)|"
                    r"signal=SIG[A-Z]{2,8}|(?:exit|line)=-?[0-9]{1,4})\b", isolation[0])
                reason = " ".join([f"ISO-{isolation[1]}", ERRORS[isolation[1]], *details])
            raise CheckFailed(f"mem {args[0]} 失败（退出码 {p.returncode}，{reason}）")
        return p.stdout

    @property
    def head(self):
        return self.git(self.project, "rev-parse", "HEAD")

    def attach(self, executable):
        self.mem("init", self.repo)
        self.mem("link", PROJECT)
        config_dir = self.home / ".config/mem"
        with (config_dir / "config.toml").open("a") as f:
            f.write(f'[codex]\nexecutable = {json.dumps(str(executable), ensure_ascii=False)}\n')
        auth = config_dir / "codex-home"
        auth.mkdir(mode=0o700)
        return auth


def access_summary(box):
    """On macOS only, test the fixed paths without reading or printing file data."""
    if sys.platform != "darwin":
        return ""
    # Open only. Missing optional files are normal. No paths or raw errors in reports.
    probe = """
export LC_ALL=C
for f in /etc/codex/managed_config.toml /etc/codex/requirements.toml /etc/codex/config.toml /etc/codex/agents "$CODEX_HOME/config.toml" "$CODEX_HOME/auth.json"; do
    if err=$( ( : < "$f" ) 2>&1 ); then
        echo OPEN
    else
        case "$err" in
            *"No such file or directory"*) echo MISSING ;;
            *"Operation not permitted"*|*"Permission denied"*) echo DENIED ;;
            *) echo UNKNOWN ;;
        esac
    fi
done
"""
    try:
        result = box.execute(["/bin/bash", "--noprofile", "--norc", "-c", probe],
                             timeout=5, stdin=subprocess.DEVNULL, capture_output=True)
    except (OSError, subprocess.SubprocessError):
        return " pathcheck=UNKNOWN"
    keys = ("managed", "requirements", "system", "agents", "config", "auth")
    values = result.stdout.splitlines()
    if result.returncode or len(values) != len(keys) or not set(values) <= {"OPEN", "MISSING", "DENIED", "UNKNOWN"}:
        return " pathcheck=UNKNOWN"
    return " " + " ".join(f"{k}={v}" for k, v in zip(keys, values, strict=True))


class Relay:
    def __init__(self, work, executable, client="chatgpt"):
        require(client in CLIENTS, "不支持的客户端标签")
        self.client = client
        self.exe = executable.resolve(strict=True)
        self.a, self.b = Machine(work / "A"), Machine(work / "B")
        self.remote = work / "hub.git"
        self.first = ("已核对表头-" + token(), "待核时区-" + token(),
                      "保留日期以便复核-" + token(), "复查第三行-" + token())
        self.challenge = "APP-" + token()
        self.files = []

    def setup(self):
        a, b = self.a, self.b
        a.git(a.home, "init", "--bare", "-b", "main", self.remote)
        a.git(a.home, "init", "-b", "main", a.project)
        a.git(a.project, "commit", "--allow-empty", "-qm", "synthetic sample A")
        a.mem("init", a.repo, "--remote", self.remote)
        a.mem("sync", "--bootstrap")
        # Synthetic official data is seeded before the automatic-write audit starts.
        (a.repo / "projects/relay.md").write_text("# Synthetic relay project\n")
        a.git(a.repo, "add", "--", "projects/relay.md")
        a.git(a.repo, "commit", "-qm", "Seed formal test file")
        a.git(a.repo, "push", "origin", "main")
        self.base = a.git(self.remote, "rev-parse", "main")
        self.official = self.snapshot(self.remote, self.base)
        b.git(b.home, "clone", "--no-local", a.project, b.project)
        b.git(b.project, "commit", "--allow-empty", "-qm", "synthetic sample B")
        b.git(b.home, "clone", "--no-local", self.remote, b.repo)
        b.attach(self.exe)
        self.auth = a.attach(self.exe)
        self.expected = (self.first[0], self.first[1], a.head, self.first[3] + "/" + self.challenge)

    def prelogin(self):
        # A normal status check in a brand-new home must reach "Not logged in".
        # Use the same executable, sandbox, config and auth directory as mem run.
        with tempfile.TemporaryDirectory(prefix="mem-run-", dir=self.a.env["TMPDIR"]) as tmp:
            box = Sandbox(self.exe, Path(tmp).resolve(), self.auth)
            try:
                box.check([("VAULT", self.a.repo / "INDEX.md"),
                           ("CONFIG", self.a.home / ".config/mem/config.toml"),
                           ("PROJECT", self.a.project / ".mem.toml")])
            except ValueError as exc:
                raise CheckFailed(str(exc)) from None
            result = adapters.login_status(box)
            if not result.returncode:
                raise CheckFailed("空白环境意外显示已登录，已停止")
            lines = (result.stdout + "\n" + result.stderr).strip().splitlines()
            if result.returncode == 1 and [s.strip().lower() for s in lines if s.strip()] == ["not logged in"]:
                return
            detail = diagnostics.classify(result, prelogin=True)
            raise CheckFailed("登录前检查未通过，未打开浏览器 · " + detail + access_summary(box))

    def network(self, report):
        # Run only before OAuth. The two curl processes receive no login state.
        with tempfile.TemporaryDirectory(prefix="mem-net-", dir=self.a.env["TMPDIR"]) as tmp:
            box = Sandbox(self.exe, Path(tmp).resolve(), self.auth)
            report(netcheck.compare(box))
            state, ws, target = netcheck.native(box)
            report(f"NET-CODEX http={state} ws={ws} ws_target={target}")
            if state == "TLS" and isolation.system_ca_available():
                print("证书检查失败。仅在设备策略允许时，可为本轮 Codex 补充 macOS 系统证书包。"
                      "保留 TLS 校验，不修改系统设置。", flush=True)
                if input("使用系统证书包复测一次？[y/N] ").strip().lower() in ("y", "yes"):
                    box.env["CODEX_CA_CERTIFICATE"] = str(isolation.SYSTEM_CA)
                    state, ws, target = netcheck.native(box)
                    report(f"NET-SYSTEM-CA http={state} ws={ws} ws_target={target}")
                    require(state == "OK", "系统证书包复测未通过，未打开登录页，未请求模型")
                    self.a.env["MEM_T9_SYSTEM_CA"] = "1"
            if state in ("UNKNOWN", "PROBE_TIMEOUT", "WARN"):
                report("T9 · 原生网络检查无确定结论，是否登录由你决定")
            elif state != "OK":
                raise CheckFailed("Codex 网络检查未通过，未打开登录页，未请求模型")

    def snapshot(self, repo, ref):
        return self.a.git(repo, "ls-tree", "-r", ref, "--", "INDEX.md", "profile.md", "projects")

    def check_record(self, machine, author, expected):
        files = {p.name for p in (machine.repo / "inbox").glob("*.md")}
        new = files.difference(self.files)
        require(len(new) == 1 and set(self.files) <= files, "预期恰好一条新交接，请检查是否生成了约定格式")
        name = new.pop()
        post = vault.parse(vault.load_text(machine.repo / "inbox" / name),
                           stored=True, project=PROJECT, author=author)
        body, _, facts = post.content.rpartition("\n" + vault.FACTS + "\n")
        require(values_from(body) == expected, f"{author} 复述与本轮预期不符")
        require(post["git_head"] == json.loads(facts)["HEAD"] == machine.head
                and post["status"] == "unverified", "来源提交或审核状态错误")
        self.files.append(name)

    def start(self):
        task = ("只做合成数据交接，不调用工具。四个标题下依次逐字填入以下四行，每段一行。"
                "不要解释，不要使用代码围栏。\n" + "\n".join(self.first))
        self.a.mem("run", "codex", "--batch", "-", task=task)
        self.check_record(self.a, "codex", self.first)
        self.b.mem("sync")
        text = self.b.mem("export")
        require(all(s in text for s in (*self.first, self.a.head, vault.FACTS, "交接后已有 1 个新提交")),
                "B 未收到 A 的完整记录、事实或 HEAD 提醒")
        return (text + "\n本轮合成测试。用户说「生成交接」后，每个标题下只填一行。"
                "Completed 和 Pending 分别逐字复制历史中 codex 的同名字段。"
                "Decisions (with reasons) 只填该记录 Facts (auto) 中的完整 HEAD。"
                f"Next step 逐字复制原 Next step，在末尾紧接 /{self.challenge} 。"
                "不要加空格、句号或代码围栏。\n")

    def receive(self, reply):
        text = validate_app(reply, self.expected)
        file = self.b.home / "reply.md"
        vault.publish(file, text + "\n")
        # Remove only our own disposable bare remote from view during this import.
        offline = self.remote.rename(self.remote.with_name("offline.git"))
        try:
            result = self.b.mem("import", file, "--author", self.client)
            require("已保存到本地" in result and self.challenge in self.b.mem("context"),
                    "离线时未保留 App 交接")
            self.check_record(self.b, self.client, self.expected)
        finally:
            offline.rename(self.remote)
        self.b.mem("sync")
        require(self.b.git(self.b.repo, "rev-parse", "HEAD") ==
                self.b.git(self.remote, "rev-parse", "main"), "恢复连接后未补推")

    def finish(self):
        task = (f"只做合成数据交接，不调用工具。仅取作者是 {self.client} 的那一条历史。"
                "逐字复述它的 Completed、Pending 和 Next step 字段，保留全部后缀。"
                "Decisions (with reasons) 只填该条 Facts (auto) 中的完整 HEAD，"
                "不要复制原 Decisions。每段仅一行，不要代码围栏。")
        self.a.mem("run", "codex", "--batch", "-", task=task)
        self.check_record(self.a, "codex", (self.expected[0], self.expected[1],
                                           self.b.head, self.expected[3]))
        self.b.mem("sync")
        self.audit()

    def audit(self):
        head = self.a.git(self.remote, "rev-parse", "main")
        revisions = self.a.git(self.remote, "rev-list", "--reverse", self.base + "..main").splitlines()
        require(len(revisions) == len(self.files) == 3, "自动提交数量异常")
        for rev, name in zip(revisions, self.files, strict=True):
            diff = self.a.git(self.remote, "diff-tree", "-r", "--no-commit-id", "--name-status", rev)
            require(diff == "A\tinbox/" + name and self.snapshot(self.remote, rev) == self.official,
                    "检测到非预期自动写入")
        for m in (self.a, self.b):
            require(m.git(m.repo, "rev-parse", "HEAD") == head
                    and self.snapshot(m.repo, head) == self.official
                    and not m.git(m.repo, "status", "--porcelain", "-uall")
                    and not m.git(m.project, "status", "--porcelain", "-uall"),
                    "双端未同步或工作区发生变化")


def read_reply(expected):
    import shlex
    while True:
        print("将回复 .md 文件拖入此处并按回车，或粘贴从 # mem-handoff 到 # end mem-handoff 的全文。输入 q 退出。", flush=True)
        first = input("> ").strip()
        if first.lower() == "q":
            raise KeyboardInterrupt
        try:
            if first == exchange.header(PROJECT):
                lines = [first]
                while lines[-1].strip() != exchange.END and len(lines) < 32:
                    line = input()
                    if line.strip().lower() == "q":
                        raise KeyboardInterrupt
                    lines.append(line)
                reply = "\n".join(lines)
            else:
                paths = shlex.split(first)
                require(len(paths) == 1 and paths[0].lower().endswith(".md"), "需要单个 Markdown 文件")
                reply = vault.load_text(Path(paths[0]).expanduser())
            return validate_app(reply, expected)
        except (OSError, ValueError):
            print("未通过，未导入。请检查本轮项目、四个字段、完整 HEAD 和结尾标记后重试。", flush=True)


def exercise(relay, output, report):
    report("A · 启动第一次 Codex 批处理")
    attachment = relay.start()
    vault.publish(output, attachment)
    report("A → B · 四段交接、Git 事实和新增提交提醒通过")
    print(f"请在 {relay.client} 新对话里只上传以下文件，勿发送授权信息。\n{output}", flush=True)
    print("发送：生成交接。按附件末尾测试要求，提供可下载的 Markdown 原文。", flush=True)
    reply = read_reply(relay.expected)
    relay.receive(reply)
    report("B · 手工返回的内容匹配，离线保存与恢复补推通过")
    report("B → A · 启动全新 Codex 批处理")
    relay.finish()
    report("B → A · 进度、待办、App 新增标记和来源 HEAD 匹配")
    report("Git · 两端一致，三次提交均只新增一份 inbox 文件，正式文件未变")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codex", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--client", choices=CLIENTS, default="chatgpt")
    args = parser.parse_args()

    def report(line):
        print(line, flush=True)
        with args.report.open("a", encoding="utf8") as f:
            f.write(line + "\n")

    try:
        # Avoid macOS's long shared temporary path for the per-run Codex home.
        parent = Path.home() / "Library/Caches" if sys.platform == "darwin" else None
        if parent is not None and (not parent.is_dir() or parent.is_symlink()):
            parent = None
        with tempfile.TemporaryDirectory(prefix="mem-t9-", dir=parent) as tmp:
            relay = Relay(Path(tmp).resolve(), args.codex, args.client)
            relay.setup()
            (relay.auth / "config.toml").write_text('cli_auth_credentials_store = "file"\n')
            relay.a.mem("doctor")
            report(f"T9 · 本机隔离探针及 CLI 参数通过，手工中转端 {args.client}")
            relay.prelogin()
            report("T9 · 登录前检查通过，沙箱内 Codex 正确识别空白登录状态")
            if sys.platform == "darwin":
                print("将使用临时空白配置检查 OpenAI 服务连接。系统 curl 在沙箱外和沙箱内各发一次"
                      "匿名 HTTPS 请求，Codex 在沙箱内检查 HTTP 和 WebSocket。不提交提示词。", flush=True)
                if input("继续网络检查？[y/N] ").strip().lower() not in ("y", "yes"):
                    raise KeyboardInterrupt
                relay.network(report)
            print("需要在官方页面临时登录 Codex，程序正常退出时清理临时授权目录。"
                  "只在许可设备运行，最多发起两次真实批处理，可能消耗额度。", flush=True)
            if input("同意继续？[y/N] ").strip().lower() not in ("y", "yes"):
                raise KeyboardInterrupt
            print("请勿转发登录地址或验证码。排障只需发送 mem-result 摘要。", flush=True)
            # Login is interactive and has its own temporary HOME. No tokens enter the report.
            login = subprocess.run([relay.exe, "login"], cwd=relay.a.home,
                                   env=dict(relay.a.env, CODEX_HOME=str(relay.auth)), timeout=300)
            require(not login.returncode, "本机临时登录失败")
            stored = (relay.auth / "auth.json").is_file()
            report("T9 · 本机临时登录完成，专用授权文件" + ("已生成" if stored else "未发现")
                   + "，正在隔离环境内检查授权可见性")
            try:
                relay.a.mem("doctor", "--login")
            except CheckFailed as exc:
                if sys.platform != "darwin" or "CX-" not in str(exc):
                    raise
                with tempfile.TemporaryDirectory(dir=relay.a.env["TMPDIR"]) as work:
                    box = Sandbox(relay.exe, Path(work).resolve(), relay.auth)
                    raise CheckFailed(str(exc) + access_summary(box)) from None
            report("T9 · 隔离环境下的 Codex 已识别登录状态，尚未验证模型服务")
            output = args.report.with_name(args.report.name + "-app.md")
            exercise(relay, output, report)
            report("T9 · Codex 双会话与手工 App 文件链路通过。工具未验证回复者身份。")
    except (KeyboardInterrupt, EOFError):
        report("T9 已取消，未完成验收")
        return 2
    except subprocess.TimeoutExpired:
        report("T9 超时，未完成验收")
        return 1
    except (OSError, ValueError, KeyError) as exc:
        # Only report our own classified failures; never include CLI output or user paths.
        report("T9 未完成 · " + (str(exc) if isinstance(exc, CheckFailed) else type(exc).__name__))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
