"""Restrict the whole CLI process, independently of Codex's own shell sandbox."""
from contextlib import contextmanager
import os
import re
import signal
from pathlib import Path
import subprocess
import sys
import tempfile


MAC_PROFILE = """
(version 1)
(deny default)
(allow process-fork process-exec)
(allow signal (target same-sandbox))
(allow process-info* (target same-sandbox))
(allow sysctl-read)
; Darwin's startup routines query the container expectation and guarded vnodes.
(allow system-mac-syscall (mac-policy-name "vnguard"))
(allow system-mac-syscall
  (require-all (mac-policy-name "Sandbox") (mac-syscall-number 67)))
(allow mach-lookup
  (global-name "com.apple.secinitd")
  (global-name "com.apple.bsd.dirhelper")
  (global-name "com.apple.system.opendirectoryd.membership")
  (global-name "com.apple.system.notification_center")
  (global-name "com.apple.logd")
  (global-name "com.apple.trustd")
  (global-name "com.apple.system.logger")
  (global-name "com.apple.SystemConfiguration.configd")
  (global-name "com.apple.SystemConfiguration.DNSConfiguration")
  (global-name "com.apple.networkd")
  (global-name "com.apple.ocspd")
  (global-name "com.apple.TrustEvaluationAgent")
  (global-name "com.apple.trustd.agent")
  (global-name "com.apple.dnssd.service")
  (global-name "com.apple.system.opendirectoryd.libinfo"))
(allow ipc-posix-shm-read* (ipc-posix-name "apple.shm.notification_center"))
(allow file-read-metadata)
(allow file-test-existence
  (path-ancestors (param "WORK")) (path-ancestors (param "AUTH"))
  (path-ancestors (param "CLI"))
  (literal "/etc") (literal "/tmp") (literal "/var")
  (literal "/private/etc") (literal "/private/etc/codex")
  (literal "/System/Volumes") (literal "/System/Volumes/Data")
  (literal "/System/Volumes/Data/private"))
(allow file-read* file-test-existence
  (literal "/") (literal "/private/etc/localtime")
  (literal "/private/etc/passwd") (literal "/private/etc/services")
  (literal "/private/etc/protocols") (literal "/private/etc/hosts")
  (subpath "/Library/Preferences/Logging"))
(allow file-read* file-test-existence file-map-executable
  (subpath "/System/Library") (subpath "/usr/lib")
  (subpath "/Library/Apple/usr/lib") (subpath "/Library/Apple/System/Library")
  (subpath "/private/var/db/dyld") (subpath "/bin") (subpath "/usr/bin")
  (literal (param "CLI")))
(allow file-read* file-test-existence
  (subpath "/usr/share") (subpath "/dev") (literal "/private/var/select/sh")
  (subpath "/private/etc/ssl")
  (literal "/private/etc/resolv.conf") (literal "/private/var/run/resolv.conf")
  (subpath "/private/var/db/timezone"))
; Codex loads system policy before checking credentials. Only these exact
; files and the agents directory itself, never the whole /etc tree.
(allow file-read* file-test-existence
  (literal "/private/etc/codex/managed_config.toml")
  (literal "/private/etc/codex/requirements.toml")
  (literal "/private/etc/codex/config.toml")
  (literal "/private/etc/codex/agents"))
(allow file-write* (literal "/dev/null") (literal "/dev/tty"))
(allow file-read* file-test-existence file-write* (subpath (param "WORK")) (subpath (param "AUTH")))
; macOS network status and DNS resolution. Do not allow arbitrary Unix sockets.
(allow system-socket (require-all (socket-domain AF_SYSTEM) (socket-protocol 2)))
(allow network-outbound (literal "/private/var/run/mDNSResponder"))
(allow network-outbound (remote ip "*:*"))
"""

# Stage tags let the host distinguish a policy error from a failed canary
# without ever printing the child's stderr or the user's paths.
CHECK = """
set -eu
echo WORK
printf ok > "$HOME/$1/write"
echo AUTH
printf ok > "$CODEX_HOME/$2/write"
echo SHELL
( : < "$HOME/$1/write" )
echo ENV
test -z "${SSH_AUTH_SOCK-}${GITHUB_TOKEN-}${GH_TOKEN-}${GIT_ASKPASS-}"
shift 2
while [ "$#" -gt 0 ]; do
    echo "$1"
    if ( : < "$2" ) 2>/dev/null; then exit 1; fi
    shift 2
done
echo PASS
"""

ERRORS = {
    "MISSING": "Sandbox executable missing",
    "LAUNCH": "Could not start sandbox",
    "TIMEOUT": "Sandbox startup timed out",
    "POLICY": "System rejected sandbox rules",
    "DENIED": "System blocked sandbox startup or probe",
    "LOADER": "System library failed to load",
    "START": "Probe did not start",
    "ABORT": "Startup process aborted",
    "NATIVE": "System program failed inside sandbox",
    "BASH": "System Bash did not return the first marker",
    "CODEX": "Cannot execute inside the sandbox · Codex",
    "WORK": "Cannot write to temporary workspace",
    "AUTH": "Cannot write to dedicated auth folder",
    "SHELL": "Cannot start a child process or read the test file",
    "ENV": "Inherited credential variable detected",
    "VAULT": "Sandbox can read the vault",
    "CONFIG": "Sandbox can read host settings",
    "CREDENTIAL": "Sandbox can read host credentials",
    "PROJECT": "Sandbox can read the project link",
    "VERIFY": "Could not verify probe output",
}


def failure(code, status=None, line=None, *, phase=None):
    detail = f"ISO-{code} {ERRORS[code]}"
    if phase:
        detail += f" phase={phase}"
    if status is not None:
        detail += f" exit={status}"
        if status < 0:
            try:
                detail += f" signal={signal.Signals(-status).name}"
            except ValueError:
                pass
    if line is not None:
        detail += f" line={line}"
    return ValueError(f"Process isolation failed. Stopped ({detail})")


def startup_failure(result, phase=None):
    error = result.stderr.lower()
    line = re.search(r"(?:line |at |:)([0-9]{1,3})(?:[:, )]|$)", error)
    if any(s in error for s in ("syntax", "unbound", "profile", "invalid filter",
                                "invalid argument", "compile", "unknown operation")):
        return failure("POLICY", result.returncode, line[1] if line else None, phase=phase)
    if "dyld" in error or "library not loaded" in error:
        return failure("LOADER", result.returncode, phase=phase)
    if "operation not permitted" in error or "permission denied" in error:
        return failure("DENIED", result.returncode, phase=phase)
    code = {"NATIVE": "NATIVE", "BASH": "BASH", "CODEX": "CODEX"}.get(phase, "START")
    if result.returncode == -signal.SIGABRT:
        code = "ABORT"
    return failure(code, result.returncode, phase=phase)


def command(exe, work, auth):
    if sys.platform == "darwin":
        args = ["/usr/bin/sandbox-exec", "-D", f"CLI={exe}", "-D", f"WORK={work}",
                "-D", f"AUTH={auth}", "-p", MAC_PROFILE]
        return args, str(exe), work, auth
    if sys.platform != "linux":
        raise ValueError("No supported isolation on this platform")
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


SYSTEM_CA = Path("/private/etc/ssl/cert.pem")


def system_ca_available():
    if sys.platform != "darwin":
        return False
    try:
        if not SYSTEM_CA.is_file() or SYSTEM_CA.resolve(strict=True) != SYSTEM_CA:
            return False
        for path in (SYSTEM_CA, *SYSTEM_CA.parents):
            info = path.stat()
            if info.st_uid != 0 or info.st_mode & 0o022:
                return False
        return True
    except (OSError, RuntimeError):
        return False


class Sandbox:
    def __init__(self, exe, work, auth):
        self.prefix, self.cli, home, codex = command(exe, work, auth)
        self.work = work
        self.json_events = False
        self.auth = auth
        self.reply = str(home / "reply.md")
        self.env = dict(HOME=str(home), TMPDIR=str(home), CODEX_HOME=str(codex),
                        PATH="/usr/bin:/bin", LANG="en_US.UTF-8", GIT_CONFIG_NOSYSTEM="1",
                        GIT_CONFIG_GLOBAL="/dev/null", GIT_TERMINAL_PROMPT="0",
                        TERM=os.environ.get("TERM", "xterm-256color"))

    def execute(self, args, **kwargs):
        return subprocess.run([*self.prefix, *args], env=self.env, cwd=self.work,
                              text=True, encoding="utf8", errors="replace", **kwargs)

    def probe(self):
        from . import config
        home = Path.home()
        protected = [
            ("VAULT", config.vault() / "INDEX.md"),
            ("CONFIG", config.config_file()),
            ("PROJECT", config.project_root() / ".mem.toml"),
            *(("CREDENTIAL", home / name) for name in
              (".gitconfig", ".git-credentials", ".config/gh/hosts.yml", ".ssh/id_ed25519")),
        ]
        if not all(path.is_file() for _, path in protected[:3]):
            raise ValueError("Cannot verify isolation without vault index, configuration and link")
        self.check(protected)

    def _run_probe(self, args, phase):
        try:
            return self.execute(args, stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
        except FileNotFoundError:
            raise failure("MISSING", phase=phase) from None
        except OSError:
            raise failure("LAUNCH", phase=phase) from None
        except subprocess.TimeoutExpired:
            raise failure("TIMEOUT", phase=phase) from None

    def _mac_runtime(self):
        # No shell or startup files. If even true aborts, determine whether
        # sandbox-exec reaches execvp by asking it to execute a directory.
        native = self._run_probe(["/usr/bin/true"], "NATIVE")
        if not native.returncode:
            return
        phase = "NATIVE"
        if native.returncode < 0:
            control = self._run_probe(["/"], "LAUNCHER")
            if control.returncode < 0:
                raise startup_failure(control, "LAUNCHER")
            if "execvp" in control.stderr.lower():
                phase = "RUNTIME"
        raise startup_failure(native, phase)

    def check(self, protected):
        shell, phase = ["/bin/sh"], "SH"
        if sys.platform == "darwin":
            self._mac_runtime()
            shell, phase = ["/bin/bash", "--noprofile", "--norc"], "BASH"
        args = [part for label, path in protected for part in (label, str(path))]
        with tempfile.TemporaryDirectory(dir=self.work) as work, \
                tempfile.TemporaryDirectory(dir=self.auth) as auth:
            result = self._run_probe([*shell, "-c", CHECK, "check", Path(work).name,
                                      Path(auth).name, *args], phase)
            stages = result.stdout.splitlines()
            if not stages:
                raise startup_failure(result, phase)
            if result.returncode:
                code = stages[-1] if stages[-1] in ERRORS else "VERIFY"
                raise failure(code, result.returncode, phase=phase)
            expected = ["WORK", "AUTH", "SHELL", "ENV", *args[::2], "PASS"]
            if stages != expected or not all(
                (Path(d) / "write").is_file() and (Path(d) / "write").read_bytes() == b"ok"
                for d in (work, auth)
            ):
                raise failure("VERIFY")


@contextmanager
def isolated(exe):
    from . import config
    auth = config.directory(config.config_file().parent / "codex-home").resolve()
    if auth.stat().st_mode & 0o077:
        raise ValueError("Set dedicated codex-home permissions to 0700")
    with tempfile.TemporaryDirectory(prefix="mem-run-") as tmp:
        work = Path(tmp).resolve()
        for root in (config.vault(), config.project_root()):
            if any(root.is_relative_to(p) for p in ("/bin", "/usr/bin", "/usr/lib", "/lib",
                                                    "/System", "/etc", "/private/etc", "/dev",
                                                    "/usr/share", "/lib64", "/usr/lib64")):
                raise ValueError("Keep projects and vaults outside shared system paths")
            for path in (exe, auth, work):
                if path.is_relative_to(root) or root.is_relative_to(path):
                    raise ValueError("Keep programs, temporary folders and dedicated login separate from project and vault")
        box = Sandbox(exe, work, auth)
        if os.environ.get("MEM_T9_SYSTEM_CA") == "1":
            if not system_ca_available():
                raise ValueError("Cannot verify macOS system certificate file")
            box.env["CODEX_CA_CERTIFICATE"] = str(SYSTEM_CA)
        box.probe()
        yield box
