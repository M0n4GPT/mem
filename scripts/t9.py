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
            "Use four headings and exactly one line per section")
    return tuple(lines[1::2])


def validate_app(reply, expected):
    lines = reply.strip().splitlines()
    require(len(lines) >= 2 and lines[0] == exchange.header(PROJECT) and lines[-1] == exchange.END,
            "Missing handoff markers. Copy the complete Markdown without code fences")
    values = values_from("\n".join(lines[1:-1]))
    require(values == expected, "Progress, pending work, source HEAD or next step differs. Import cancelled")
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
        require(not p.returncode, f"Synthetic repository Git {args[0]} failed")
        return p.stdout.strip()

    def mem(self, *args, task=None):
        p = subprocess.run([MEM, *args], cwd=self.project, env=self.env, input=task,
                           text=True, encoding="utf8", capture_output=True, timeout=390)
        if p.returncode:
            hints = ("Process isolation failed", "Cannot execute inside the sandbox", "Missing required capabilities", "Cannot determine Codex version",
                     "Handoff identifier", "Handoff end marker", "Handoff body format", "Possible credential", "Timeout", "401",
                     "403", "429", "Network connection failed", "Codex exit code", "Budget too small", "Sync failed")
            reason = next((s for s in hints if s in p.stderr), "Check installation, sign-in and network access")
            diagnostic = diagnostics.from_report(p.stderr)
            if diagnostic:
                reason = diagnostic
            isolation = re.search(r"ISO-([A-Z]+) [^\n）]+", p.stderr)
            if isolation and isolation[1] in ERRORS:
                details = re.findall(
                    r"\b(?:phase=(?:LAUNCHER|RUNTIME|NATIVE|BASH|SH|CODEX)|"
                    r"signal=SIG[A-Z]{2,8}|(?:exit|line)=-?[0-9]{1,4})\b", isolation[0])
                reason = " ".join([f"ISO-{isolation[1]}", ERRORS[isolation[1]], *details])
            raise CheckFailed(f"mem {args[0]} failed (exit {p.returncode}, {reason})")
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
        require(client in CLIENTS, "Unsupported client label")
        self.client = client
        self.exe = executable.resolve(strict=True)
        self.a, self.b = Machine(work / "A"), Machine(work / "B")
        self.remote = work / "hub.git"
        self.first = ("Checked-header-" + token(), "Check-time-zone-" + token(),
                      "Keep-date-for-review-" + token(), "Review-row-three-" + token())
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
                raise CheckFailed("Unexpected login in an empty environment. Stopped")
            lines = (result.stdout + "\n" + result.stderr).strip().splitlines()
            if result.returncode == 1 and [s.strip().lower() for s in lines if s.strip()] == ["not logged in"]:
                return
            detail = diagnostics.classify(result, prelogin=True)
            raise CheckFailed("Pre-login check failed before opening a browser · " + detail + access_summary(box))

    def network(self, report):
        # Run only before OAuth. The two curl processes receive no login state.
        with tempfile.TemporaryDirectory(prefix="mem-net-", dir=self.a.env["TMPDIR"]) as tmp:
            box = Sandbox(self.exe, Path(tmp).resolve(), self.auth)
            report(netcheck.compare(box))
            state, ws, target = netcheck.native(box)
            report(f"NET-CODEX http={state} ws={ws} ws_target={target}")
            if state == "TLS" and isolation.system_ca_available():
                print("Certificate check failed. If device policy allows, add the macOS system CA bundle for this session. "
                      "TLS verification stays enabled. System settings remain unchanged.", flush=True)
                if input("Retry once with system certificates? [y/N] ").strip().lower() in ("y", "yes"):
                    box.env["CODEX_CA_CERTIFICATE"] = str(isolation.SYSTEM_CA)
                    state, ws, target = netcheck.native(box)
                    report(f"NET-SYSTEM-CA http={state} ws={ws} ws_target={target}")
                    require(state == "OK", "System certificate check failed before login or model access")
                    self.a.env["MEM_T9_SYSTEM_CA"] = "1"
            if state in ("UNKNOWN", "PROBE_TIMEOUT", "WARN"):
                report("T9 · Network check inconclusive. You can choose whether to sign in")
            elif state != "OK":
                raise CheckFailed("Network check failed before login or model access")

    def snapshot(self, repo, ref):
        return self.a.git(repo, "ls-tree", "-r", ref, "--", "INDEX.md", "profile.md", "projects")

    def check_record(self, machine, author, expected):
        files = {p.name for p in (machine.repo / "inbox").glob("*.md")}
        new = files.difference(self.files)
        require(len(new) == 1 and set(self.files) <= files, "Expected one new handoff. Check its format")
        name = new.pop()
        post = vault.parse(vault.load_text(machine.repo / "inbox" / name),
                           stored=True, project=PROJECT, author=author)
        body, _, facts = post.content.rpartition("\n" + vault.FACTS + "\n")
        require(values_from(body) == expected, f"Unexpected response from {author}")
        require(post["git_head"] == json.loads(facts)["HEAD"] == machine.head
                and post["status"] == "unverified", "Invalid source revision or review status")
        self.files.append(name)

    def start(self):
        task = ("Synthetic handoff only. Use no tools. Copy these four lines verbatim under the four headings, one line each. "
                "No commentary or code fences.\n" + "\n".join(self.first))
        self.a.mem("run", "codex", "--batch", "-", task=task)
        self.check_record(self.a, "codex", self.first)
        self.b.mem("sync")
        text = self.b.mem("export")
        require(all(s in text for s in (*self.first, self.a.head, vault.FACTS, "1 new commit since handoff")),
                "B did not receive the full record, facts or HEAD warning from A")
        return (text + "\nSynthetic test. When asked to generate a handoff, write one line per heading. "
                "Copy Completed and Pending verbatim from the codex record. "
                "For Decisions (with reasons), give only the full HEAD from Facts (auto). "
                f"Copy Next step verbatim and append /{self.challenge} immediately. "
                "Add no spaces, periods or code fences.\n")

    def receive(self, reply):
        text = validate_app(reply, self.expected)
        file = self.b.home / "reply.md"
        vault.publish(file, text + "\n")
        # Remove only our own disposable bare remote from view during this import.
        offline = self.remote.rename(self.remote.with_name("offline.git"))
        try:
            result = self.b.mem("import", file, "--author", self.client)
            require("Saved locally" in result and self.challenge in self.b.mem("context"),
                    "Offline app handoff was lost")
            self.check_record(self.b, self.client, self.expected)
        finally:
            offline.rename(self.remote)
        self.b.mem("sync")
        require(self.b.git(self.b.repo, "rev-parse", "HEAD") ==
                self.b.git(self.remote, "rev-parse", "main"), "Push did not resume after reconnecting")

    def finish(self):
        task = (f"Synthetic handoff only. Use no tools. Select only the record by {self.client}. "
                "Copy Completed, Pending and Next step verbatim with every suffix. "
                "For Decisions (with reasons), use only the full HEAD from Facts (auto). "
                "Do not copy the original Decisions. Use one line per section without code fences.")
        self.a.mem("run", "codex", "--batch", "-", task=task)
        self.check_record(self.a, "codex", (self.expected[0], self.expected[1],
                                           self.b.head, self.expected[3]))
        self.b.mem("sync")
        self.audit()

    def audit(self):
        head = self.a.git(self.remote, "rev-parse", "main")
        revisions = self.a.git(self.remote, "rev-list", "--reverse", self.base + "..main").splitlines()
        require(len(revisions) == len(self.files) == 3, "Unexpected automatic commit count")
        for rev, name in zip(revisions, self.files, strict=True):
            diff = self.a.git(self.remote, "diff-tree", "-r", "--no-commit-id", "--name-status", rev)
            require(diff == "A\tinbox/" + name and self.snapshot(self.remote, rev) == self.official,
                    "Unexpected automatic write")
        for m in (self.a, self.b):
            require(m.git(m.repo, "rev-parse", "HEAD") == head
                    and self.snapshot(m.repo, head) == self.official
                    and not m.git(m.repo, "status", "--porcelain", "-uall")
                    and not m.git(m.project, "status", "--porcelain", "-uall"),
                    "Devices differ or the working tree changed")


def read_reply(expected):
    import shlex
    while True:
        print("Drag the reply .md file here and press Enter, or paste everything from # mem-handoff to # end mem-handoff. Enter q to quit.", flush=True)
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
                require(len(paths) == 1 and paths[0].lower().endswith(".md"), "Provide one Markdown file")
                reply = vault.load_text(Path(paths[0]).expanduser())
            return validate_app(reply, expected)
        except (OSError, ValueError):
            print("Import cancelled. Check the project, four fields, full HEAD and end marker.", flush=True)


def exercise(relay, output, report):
    report("A · Starting the first Codex batch")
    attachment = relay.start()
    vault.publish(output, attachment)
    report("A → B · Four sections, Git facts and commit warning verified")
    print(f"In a new {relay.client} conversation, upload only this file. Keep credentials private.\n{output}", flush=True)
    print("Ask the app to generate a downloadable Markdown handoff following the test instructions at the end of the attachment.", flush=True)
    reply = read_reply(relay.expected)
    relay.receive(reply)
    report("B · Reply matched. Offline storage and retry passed")
    report("B → A · Starting a fresh Codex batch")
    relay.finish()
    report("B → A · Progress, pending work, app marker and source HEAD matched")
    report("Git · Both sides match. Three inbox additions. Approved files unchanged")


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
            report(f"T9 · Isolation and CLI checks passed. Manual client {args.client}")
            relay.prelogin()
            report("T9 · Pre-login check passed. Sandboxed Codex recognized a signed-out environment")
            if sys.platform == "darwin":
                print("Checking OpenAI with a temporary profile. System curl sends one anonymous HTTPS request inside and one outside the sandbox. "
                      "Codex checks HTTP and WebSocket inside the sandbox. No prompts sent.", flush=True)
                if input("Continue network checks? [y/N] ").strip().lower() not in ("y", "yes"):
                    raise KeyboardInterrupt
                relay.network(report)
            print("Sign in temporarily on the official Codex page. Normal exit removes the temporary auth folder. "
                  "Use only an authorized device. Up to two live sessions may consume quota.", flush=True)
            if input("Continue? [y/N] ").strip().lower() not in ("y", "yes"):
                raise KeyboardInterrupt
            print("Keep login links and codes private. Share only the redacted report.", flush=True)
            # Login is interactive and has its own temporary HOME. No tokens enter the report.
            login = subprocess.run([relay.exe, "login"], cwd=relay.a.home,
                                   env=dict(relay.a.env, CODEX_HOME=str(relay.auth)), timeout=300)
            require(not login.returncode, "Temporary sign-in failed")
            stored = (relay.auth / "auth.json").is_file()
            report("T9 · Temporary sign-in complete. Auth file " + ("created" if stored else "missing")
                   + ". Checking sandbox access")
            try:
                relay.a.mem("doctor", "--login")
            except CheckFailed as exc:
                if sys.platform != "darwin" or "CX-" not in str(exc):
                    raise
                with tempfile.TemporaryDirectory(dir=relay.a.env["TMPDIR"]) as work:
                    box = Sandbox(relay.exe, Path(work).resolve(), relay.auth)
                    raise CheckFailed(str(exc) + access_summary(box)) from None
            report("T9 · Codex sees the login in the sandbox. Model access remains untested")
            output = args.report.with_name(args.report.name + "-app.md")
            exercise(relay, output, report)
            report("T9 · Two Codex sessions and manual file transfer passed. Sender identity was not verified.")
    except (KeyboardInterrupt, EOFError):
        report("T9 cancelled before completion")
        return 2
    except subprocess.TimeoutExpired:
        report("T9 timed out")
        return 1
    except (OSError, ValueError, KeyError) as exc:
        # Only report our own classified failures; never include CLI output or user paths.
        report("T9 incomplete · " + (str(exc) if isinstance(exc, CheckFailed) else type(exc).__name__))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
