"""T9 connectivity checks. Keep only fixed categories, never URLs or native output."""
import json
import re
import subprocess

CURL = ["/usr/bin/curl", "-q", "--silent", "--head", "--proto", "=https",
        "--connect-timeout", "6", "--max-time", "10", "--output", "/dev/null",
        "--write-out", "%{http_code}", "https://chatgpt.com/backend-api/codex/responses"]
FAILURES = {5: "PROXY", 6: "DNS", 7: "CONNECT", 28: "TIMEOUT", 35: "TLS",
            51: "CERT", 52: "EMPTY", 55: "SEND", 56: "RECV", 60: "CERT",
            77: "CAFILE", 92: "HTTP2"}
OPTIONS = dict(stdin=subprocess.DEVNULL, capture_output=True)


def curl(box, *, host):
    # The host control uses the system curl only, in the same empty environment.
    try:
        if host:
            result = subprocess.run(CURL, env=box.env, cwd=box.work, text=True,
                                    errors="replace", timeout=12, **OPTIONS)
        else:
            result = box.execute(CURL, timeout=12, **OPTIONS)
    except subprocess.TimeoutExpired:
        return "TIMEOUT"
    except OSError:
        return "LAUNCH"
    if result.returncode:
        return FAILURES.get(result.returncode, "ERROR")
    if re.fullmatch("[1-5][0-9]{2}", result.stdout):
        return "HTTP" + result.stdout
    return "UNKNOWN"


def compare(box):
    host = curl(box, host=True)
    sandbox = curl(box, host=False)
    return f"NET-HTTPS host={host} sandbox={sandbox}"


def parse(output):
    checks = json.loads(output)["checks"]
    http = checks["network.provider_reachability"]
    details = http.get("details") or {}
    target = str(details.get("ChatGPT inference URL", "")).lower()
    state = {"ok": "OK", "fail": "FAIL", "warning": "WARN"}.get(http["status"], "UNKNOWN")
    if state == "FAIL":
        for pattern, code in [(r"tls|certificate", "TLS"), (r"dns|lookup", "DNS"),
                              (r"timeout|timed out", "TIMEOUT"), ("connect failed", "CONNECT")]:
            if re.search(pattern, target):
                state = code
                break
    ws = checks.get("network.websocket_reachability") or {}
    ws_state = {"ok": "OK", "fail": "FAIL", "warning": "WARN"}.get(ws.get("status"), "UNKNOWN")
    ws_details = ws.get("details") or {}
    endpoint = str(ws_details.get("endpoint", ""))
    ws_target = ("CHATGPT" if endpoint.startswith("wss://chatgpt.com/") else
                 "API" if endpoint.startswith("wss://api.openai.com/") else "OTHER")
    dns = str(ws_details.get("DNS", "")).lower()
    if "lookup failed" in dns:
        ws_state = "DNS"
    return state, ws_state, ws_target


def native(box):
    try:
        result = box.execute([box.cli, "doctor", "--network-only", "--json"],
                             timeout=45, **OPTIONS)
        return parse(result.stdout)
    except subprocess.TimeoutExpired:
        return "PROBE_TIMEOUT", "UNKNOWN", "OTHER"
    except (OSError, TypeError, ValueError, RecursionError, AttributeError, KeyError):
        return "UNKNOWN", "UNKNOWN", "OTHER"
