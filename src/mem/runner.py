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
        raise ValueError("Choose only one of project, profile and clean")
    if batch is not None:
        if not batch.strip():
            raise ValueError("Empty batch task")
        scan(batch)
    elif not clean and not allow_argv:
        raise ValueError("Interactive prompts appear in process arguments and session history. Use --allow-argv to accept or choose --batch")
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
            report("Codex timed out. Nothing saved")
            return 124
        if code:
            report(f"Codex exit code {code}. Nothing saved")
            return code if code > 0 else 128 - code
        if not selected:
            if message:
                print(message)
            report("Project handoff disabled for this session")
        elif not message or message == "NO_HANDOFF":
            report("No handoff found. Use mem handoff --manual to add one")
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
                                    else "Check local configuration and permissions"))

    def project():
        with session.checkout() as binding:
            return f"{binding}. Ignore rules, session lock and outbox ready"

    def state():
        root = config.vault()
        with gitsync.locked(root):
            if config.git(root, "status", "--porcelain").stdout:
                raise ValueError("Uncommitted changes. Check git status")
            if "origin" not in config.git(root, "remote").stdout.split():
                return "Local only. No origin"
            p = config.git(root, "rev-list", "--left-right", "--count",
                           "HEAD...refs/remotes/origin/main", check=False)
            if p.returncode:
                return "No local origin/main reference. Check initial sync"
            ahead, behind = p.stdout.split()
            return f"Ahead {ahead}, behind {behind} relative to cached origin/main. Offline check"

    def codex():
        with isolation.isolated(adapters.executable("codex")) as box:
            version = adapters.capabilities(box)
            if login:
                adapters.check_login(box)
                return version + ". Sandbox recognizes sign-in. No model call"
            return version + ". Isolation and CLI checks passed. Login and model untested"

    check("Projects", project)
    check("Sync", state)
    check("Codex", codex)
    return int(bool(errors))
