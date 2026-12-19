"""One reviewed batch, no raw messages or exports in Git."""
from datetime import datetime
import difflib
import re
from pathlib import Path
import subprocess

from . import config, gitsync, history, review, vault

def origin():
    url = review.destination(config.vault())
    if not re.fullmatch(r"https://github\.com/[A-Za-z0-9][A-Za-z0-9-]{0,38}/agent-memory\.git", url or ""):
        raise ValueError("Expected an HTTPS origin for your private agent-memory repository.")
    return url


def verify_private():
    repo = origin().removeprefix("https://github.com/").removesuffix(".git")
    gh = Path.home() / "MemPersonal/bin/gh"
    def api(*args):
        proc = subprocess.run([gh, "api", "--hostname", "github.com", *args],
                              capture_output=True, text=True, timeout=20)
        return proc.stdout.strip() if not proc.returncode else ""
    if (api("user", "--jq", ".login") != repo.split("/")[0] or
        api("repos/" + repo, "--jq",
            'if .private and .visibility=="private" and .permissions.push and .default_branch=="main" then .full_name else "" end') != repo):
        raise ValueError("Cannot verify account, privacy or permissions. Publication stopped")


def plan(root, omit, clear):
    omit = [history.KEYS.get(k, k) for k in omit]
    if set(omit) - history.VALUES.keys():
        raise ValueError("Unknown category to exclude")
    head = review.clean_head(root)
    if review.destination(root) != origin():
        raise ValueError("Use the HTTPS URL for your personal private vault")
    folder = vault.record_directory(root, "imports")
    path = folder / "chatgpt.md"
    if path.is_symlink():
        raise ValueError("Symlinks are not allowed")
    before = vault.load_text(path) if path.exists() else ""
    review.tracked(root, history.TARGET, before if path.exists() else None)
    if path.exists() and not before:
        raise ValueError("Existing file is not a managed snapshot")
    old = history.parse(before) if before else []
    if clear:
        rows = []
    else:
        db = history.read_db()
        try:
            rows, _ = history.snapshot(db, datetime.now(vault.UTC).date())
        finally:
            db.close()
        rows = [row for row in rows if row[0] not in omit]
        previous = {key: day for key,_,day,_ in old}
        if any(stamp < previous.get(k, "") for k,_,stamp,_ in rows):
            raise ValueError("Evidence predates a published preference. Use a newer export or omit the category")
        if not rows:
            raise ValueError("No eligible candidates. Current version unchanged")
    after = history.render(rows)
    history.parse(after)
    return head, before, after


def publish(omit, clear, confirm):
    root = config.vault()
    with gitsync.locked(root):
        head, before, after = plan(root, omit, clear)
    if before == after or (not before and clear):
        return "No changes"
    diff = "".join(difflib.unified_diff(before.splitlines(True), after.splitlines(True),
                                        "Current", "Proposed", n=10))
    target_url = origin()
    preview = (f"{target_url} → main/{history.TARGET}\nThis replaces the entire file and removes missing or excluded categories."
               "\nFields are category, value, evidence date and expiry. Git retains previous versions.\n" + diff)
    if not confirm(preview):
        return "Cancelled without writing or pushing"
    with gitsync.locked(root):
        if origin() != target_url or config.vault()!=root or plan(root, omit, clear)!=(head, before, after):
            raise ValueError("State changed after preview. Review again")
        verify_private()
        review.verify_base(root, head)
        revision = review.commit_changes(root, head, {history.TARGET: after}, "Update personal preference snapshot")
        if review.destination(root)==target_url:
            push = gitsync.network(root, "push", "--no-follow-tags", "--porcelain",
                                   "origin", f"{revision}:refs/heads/main")
            if push is not None and not push.returncode:
                return "Pushed preference snapshot " + revision[:12]
        raise ValueError(f"Committed {revision[:12]} locally. Push unconfirmed. Verify before publishing again")
