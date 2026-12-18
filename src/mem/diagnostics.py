"""Only fixed labels and process exit codes may cross the CLI/report boundary."""
import json
import re


# Specific errors take precedence over generic transport symptoms.
RULES = (
    ("AUTH", "401 授权失败", r"\b401\b|unauthorized|invalid_grant|token (?:has )?expired"),
    ("FORBIDDEN", "403 访问被拒", r"\b403\b|forbidden"),
    ("LIMIT", "429 或额度受限", r"\b429\b|usage limit|quota exceeded|rate.limit"),
    ("LOGIN", "隔离环境未识别登录状态", r"not logged in|please (?:run codex )?login|login required|missing bearer"),
    ("MODEL", "模型不可用或不支持", r"model_not_found|model .*not (?:supported|available|found)"),
    ("SOCKET", "本机套接字路径过长", r"sun_path|socket path .*long|path must be shorter|path too long"),
    ("DAEMON", "后台服务或 CLI 包不完整", r"no complete local package|failed to start daemon"),
    ("DNS", "域名解析失败", r"\bdns\b|failed to lookup address|nodename nor servname|name or service not known"),
    ("TLS", "TLS 或证书校验失败", r"\btls\b|certificate|unknownissuer|ssl error|trust evaluation"),
    ("PROXY", "代理连接异常", r"proxy (?:connect|error)|tunnel unsuccessful"),
    ("PERMISSION", "系统拒绝文件或进程操作", r"operation not permitted|permission denied|read.only file system|os error (?:1|13|30)\b"),
    ("STORE", "本地状态或数据库异常", r"sqlite|database is locked|unable to open database"),
    ("CONFIG", "参数或配置异常", r"toml parse|loading config|invalid config|unexpected argument"),
    ("TIMEOUT", "请求超时", r"timed out|timeout|deadline exceeded"),
    ("SERVER", "远端服务异常", r"\b50[0234]\b|server_error"),
    ("REFUSED", "连接被拒绝", r"connection refused"),
    ("RESET", "连接被重置或关闭", r"connection (?:reset|closed)|broken pipe"),
    ("HTTP", "HTTP 协议异常", r"http/2 error|http2 error|http2 protocol"),
    ("SEND", "请求发送失败", r"error sending request"),
    ("STREAM", "响应流中断", r"stream disconnected|stream ended|unexpected eof"),
    ("WEBSOCKET", "WebSocket 连接异常", r"websocket"),
    ("NETWORK", "网络连接失败", r"connect error|network (?:error|unreachable)|failed to connect"),
    ("PANIC", "CLI 运行异常", r"panicked at|fatal runtime error"),
)
LABELS = {key: label for key, label, _ in RULES}
LABELS.update(UNKNOWN="未识别的 CLI 错误", SIGNAL="进程被信号中止", NOLOGIN="登录状态检查失败")
# Refine permission errors only when the CLI itself identifies the operation.
DENIED = (
    ("SYSTEMCFG", "读取 Codex 系统配置受阻", "/etc/codex/"),
    ("AUTHFILE", "访问专用授权文件受阻", "auth.json"),
    ("CONFIGREAD", "加载配置时权限不足", "loading config"),
    ("HOMEDIR", "访问 Codex 目录受阻", "codex_home"),
    ("LOGINREAD", "读取登录状态时权限不足", "checking login status"),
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
