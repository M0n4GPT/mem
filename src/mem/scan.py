"""High-confidence credential patterns. Never include the matched text in errors."""
import re

PATTERNS = {
    "private-key": r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY(?: BLOCK)?-----",
    "github": r"(?:gh[pousr]_|github_pat_)[a-zA-Z0-9_]{20,}",
    "openai": r"sk-[A-Za-z0-9_-]{20,}",
    "google": r"AIza[\w-]{30,}",
    "aws": r"(?:AKIA|ASIA)[A-Z0-9]{16}",
    "bearer": r"(?i)\bbearer\s+[a-z0-9_.=-]{16,}",
    "assignment": r"""(?i)\b(?:api[_-]?key|access[_-]?token|password|aws_secret_access_key)\s*[:=]\s*["']?[^\s"']{8,}""",
}


def scan(text):
    for label, pattern in PATTERNS.items():
        hit = re.search(pattern, text)
        if hit:
            line = 1 + text.count("\n", 0, hit.start())
            raise ValueError(f"Possible credential {label} on line {line}")
