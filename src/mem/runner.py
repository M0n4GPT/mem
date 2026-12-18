"""Host side of mem run. Do not trust agent-supplied facts or metadata."""
import subprocess
import sys

from . import adapters, config, context, exchange, gitsync, isolation, session
from .scan import scan


def report(message):
    print(message, file=sys.stderr, flush=True)


def run(agent, project=None, profile=False, clean=False, budget=4000,
        batch=None, allow_argv=False):
    if sum([project is not None, profile, clean]) > 1:
        raise ValueError("项目、profile 与 clean 互斥")
    if batch is not None:
        if not batch.strip():
            raise ValueError("批处理任务为空")
        scan(batch)
    elif not clean and not allow_argv:
        raise ValueError("交互首条提示会出现在进程参数和会话历史中。确认后加 --allow-argv，或使用 --batch")
    if not clean:
        context.render([], budget)
    exe = adapters.executable(agent)
    with session.checkout(project) as binding, isolation.isolated(exe) as box:
        adapters.capabilities(box, interactive=batch is None, batch=batch is not None)
        if not clean:
            report(gitsync.sync())
        selected = None if (clean or profile) else binding
        history = context.build(selected, profile, clean, budget)
        try:
            code, message = adapters.launch(box, history, selected, batch)
        except subprocess.TimeoutExpired:
            report("Codex 超时，未自动入库")
            return 124
        if code:
            report(f"Codex 退出码 {code}，未自动入库")
            return code if code > 0 else 128 - code
        if not selected:
            if message:
                print(message)
            report("本次未启用项目交接")
        elif not message or message == "NO_HANDOFF":
            report("没有交接，可用 mem handoff --manual 补录")
        else:
            session.project_info(binding)
            report(exchange.accept(message, agent, binding))
            print(message)
        return 0


def doctor(login=False):
    errors = []

    def check(label, fn):
        try:
            report(label + " · " + fn())
        except (KeyError, OSError, ValueError, subprocess.SubprocessError) as err:
            errors.append(label)
            report(label + " · " + (str(err) if isinstance(err, ValueError)
                                    else "请检查本机配置和权限"))

    def project():
        with session.checkout() as binding:
            return f"{binding}，忽略规则、会话锁和 outbox 正常"

    def state():
        root = config.vault()
        with gitsync.locked(root):
            if config.git(root, "status", "--porcelain").stdout:
                raise ValueError("有未提交改动，请检查 git status")
            if "origin" not in config.git(root, "remote").stdout.split():
                return "仅本地，无 origin"
            p = config.git(root, "rev-list", "--left-right", "--count",
                           "HEAD...refs/remotes/origin/main", check=False)
            if p.returncode:
                return "尚无 origin/main 的本地记录，请检查首次同步"
            ahead, behind = p.stdout.split()
            return f"相对本地 origin/main 领先 {ahead}，落后 {behind}，未联网"

    def codex():
        with isolation.isolated(adapters.executable("codex")) as box:
            version = adapters.capabilities(box)
            if login:
                adapters.check_login(box)
                return version + "，隔离环境能识别登录状态，未请求模型"
            return version + "，隔离探针及参数通过，未验证登录或模型"

    check("项目", project)
    check("同步", state)
    check("Codex", codex)
    return int(bool(errors))
