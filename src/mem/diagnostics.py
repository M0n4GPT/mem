"""Only fixed labels and process exit codes may cross the CLI/report boundary."""
import json
import re


# Specific errors take precedence over generic transport symptoms.
RULES = (
    ("AUTH", "401 authentication failed", r"\b401\b|unauthorized|invalid_grant|token (?:has )?expired"),
    ("FORBIDDEN", "403 access denied", r"\b403\b|forbidden"),
    ("LIMIT", "429 rate or quota limit", r"\b429\b|usage limit|quota exceeded|rate.limit"),
    ("LOGIN", "Sandbox could not detect sign-in", r"not logged in|please (?:run codex )?login|login required|missing bearer"),
    ("MODEL", "Model unavailable or unsupported", r"model_not_found|model .*not (?:supported|available|found)"),
    ("SOCKET", "Local socket path too long", r"sun_path|socket path .*long|path must be shorter|path too long"),
    ("DAEMON", "Incomplete daemon or CLI package", r"no complete local package|failed to start daemon"),
    ("DNS", "DNS lookup failed", r"\bdns\b|failed to lookup address|nodename nor servname|name or service not known"),
    ("TLS", "TLS or certificate validation failed", r"\btls\b|certificate|unknownissuer|ssl error|trust evaluation"),
    ("PROXY", "Proxy connection failed", r"proxy (?:connect|error)|tunnel unsuccessful"),
    ("PERMISSION", "System denied file or process access", r"operation not permitted|permission denied|read.only file system|os error (?:1|13|30)\b"),
    ("STORE", "Local storage error", r"sqlite|database is locked|unable to open database"),
    ("CONFIG", "Invalid arguments or settings", r"toml parse|loading config|invalid config|unexpected argument"),
    ("TIMEOUT", "Request timed out", r"timed out|timeout|deadline exceeded"),
    ("SERVER", "Remote service error", r"\b50[0234]\b|server_error"),
    ("REFUSED", "Connection refused", r"connection refused"),
    ("RESET", "Connection reset or closed", r"connection (?:reset|closed)|broken pipe"),
    ("HTTP", "HTTP protocol error", r"http/2 error|http2 error|http2 protocol"),
    ("SEND", "Request failed", r"error sending request"),
    ("STREAM", "Response stream interrupted", r"stream disconnected|stream ended|unexpected eof"),
    ("WEBSOCKET", "WebSocket connection error", r"websocket"),
    ("NETWORK", "Network connection failed", r"connect error|network (?:error|unreachable)|failed to connect"),
    ("PANIC", "CLI runtime error", r"panicked at|fatal runtime error"),
)
LABELS = {key: label for key, label, _ in RULES}
LABELS.update(UNKNOWN="Unknown CLI error", SIGNAL="Process terminated by signal", NOLOGIN="Login status check failed")
# Refine permission errors only when the CLI itself identifies the operation.
DENIED = (
    ("SYSTEMCFG", "Cannot read system Codex settings", "/etc/codex/"),
    ("AUTHFILE", "Cannot access dedicated credentials", "auth.json"),
    ("CONFIGREAD", "Permission denied loading settings", "loading config"),
    ("HOMEDIR", "Cannot access the Codex directory", "codex_home"),
    ("LOGINREAD", "Permission denied checking sign-in", "checking login status"),
)
LABELS.update({key: label for key, label, _ in DENIED})
STAGES = {"PRELOGIN", "LOGIN", "START", "THREAD", "TURN", "FAILED", "COMPLETE"}


def render(code, phase, status, helper=False):
    return (f"CX-{code} phase={phase} exit={status}" +
            (" helper=blocked" if helper else "") + " " + LABELS[code])


def from_report(text):
    match = re.search(r"^CX-([A-Z]+) phase=([A-Z]+) exit=(-?\d{1,4})\b( helper=blocked)?", text, re.M)
    if match and match[1] in LABELS and match[2] in STAGES:
        return render(match[1], match[2], int(match[3]), bool(match[4]))


def classify(result, *, login=False, prelogin=False):
    phase = "PRELOGIN" if prelogin else "LOGIN" if login else "START"
    messages = []
    for line in (() if login or prelogin else (result.stdout or "").splitlines()):
        try:
            event = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if not isinstance(event, dict):
            continue
        kind = event.get("type")
        if kind == "thread.started":
            phase = "THREAD"
        elif kind == "turn.started":
            phase = "TURN"
        elif kind == "turn.completed":
            phase = "COMPLETE"
        elif kind in ("error", "turn.failed"):
            if kind == "turn.failed":
                phase = "FAILED"
            messages.append(str(event.get("error", event.get("message", ""))))
    stderr = (result.stderr or "").lower()
    helper = "cannot create codex helper binaries" in stderr
    # Ignore informational warnings when classifying the failure.
    messages.extend(line for line in stderr.splitlines() if not line.startswith("warning:"))
    if login or prelogin:
        messages.append(result.stdout or "")
    detail = "\n".join(messages).lower()
    code = "NOLOGIN" if login or prelogin else "UNKNOWN"
    if result.returncode < 0:
        code = "SIGNAL"
    else:
        for key, _, pattern in RULES:
            if re.search(pattern, detail):
                code = key
                break
    if code == "PERMISSION":
        code = next((key for key, _, hint in DENIED if hint in detail), code)
    return render(code, phase, result.returncode, helper)
