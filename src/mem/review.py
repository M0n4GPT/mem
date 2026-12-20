"""Human review of committed handoffs. Never accept paths as record IDs."""
from dataclasses import dataclass
from datetime import datetime
import hashlib
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from frontmatter import Post

from . import config, context, gitsync, vault
from .config import git
from .scan import scan

INBOX = "inbox"


def safe_text(text):
    scan(text)
    if any(not c.isprintable() and c not in "\n\t\u3000\xa0" for c in text):
        raise ValueError("Record contains invisible control characters")
    return text


def entries(root, folder):
    path = vault.record_directory(root, folder)
    for entry in path.glob("*.md"):
        if not gitsync.NAME.fullmatch("inbox/" + entry.name):
            raise ValueError("Invalid handoff filename")
        yield entry


@dataclass(frozen=True)
class Record:
    path: Path
    raw: str
    post: Post

    @property
    def key(self):
        return self.path.stem

    def summary(self, root):
        p = self.post
        now = datetime.now(vault.UTC)
        age = "Expired" if p["expires"] <= now else "Active" if p["created"] <= now else "Not yet active"
        return (f"{self.key} | {p['project']} | {p['author']} | {p['status']} | "
                f"{p['created'].isoformat()} → {p['expires'].isoformat()} | "
                f"{age} | {self.path.parent.relative_to(root)}")


def read_record(path):
    raw = safe_text(vault.load_text(path))
    post = vault.parse(raw, stored=True)
    stamp = post["created"].strftime("%Y%m%dT%H%M%SZ")
    if path.stem != f"{stamp}-{post['author']}-{str(post['digest'])[:16]}":
        raise ValueError("Record ID and metadata differ")
    return Record(path, raw, post)


def resolve(root, key):
    if not re.fullmatch("[a-zA-Z0-9_-]+", key):
        raise ValueError("Invalid handoff ID")
    paths = [p for folder in (INBOX, vault.PROMOTED, vault.REJECTED) for p in entries(root, folder)
             if p.stem.startswith(key) or p.stem[-16:].startswith(key)]
    if not paths:
        raise ValueError("Handoff not found")
    if len(paths) != 1:
        raise ValueError("Ambiguous handoff ID. Enter the full ID")
    return read_record(paths[0])


def inbox(project=None):
    if project is not None:
        config.identifier(project)
    root = config.vault()
    with gitsync.locked(root):
        records = [read_record(p) for p in entries(root, INBOX)]
        records.sort(key=lambda r: (r.post["created"], r.key), reverse=True)
        return "\n".join(r.summary(root) for r in records
                         if project is None or project == r.post["project"]) or "Inbox empty"


def show(key):
    root = config.vault()
    with gitsync.locked(root):
        r = resolve(root, key)
        return f"{r.summary(root)}\n\n{r.raw}"


def clean_head(root):
    pending = ("rebase-apply", "rebase-merge", "MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD")
    if (git(root, "branch", "--show-current").stdout.strip() != "main"
            or any((root / ".git" / n).exists() for n in pending)
            or git(root, "status", "--porcelain", "-uall").stdout):
        raise ValueError("Review requires a clean main branch. Check git status in the vault")
    return git(root, "rev-parse", "HEAD").stdout.strip()


def tracked(root, name, text):
    # Reject ignored files, aliases on case-insensitive filesystems and filter conversions.
    info = git(root, "ls-tree", "HEAD", "--", name).stdout
    if text is None:
        if info:
            raise ValueError("Target missing")
        return
    blob = git(root, "hash-object", "--stdin", stdin=text).stdout.strip()
    if info != f"100644 blob {blob}\t{name}\n":
        raise ValueError("Review requires an exact match with the committed regular file")


@dataclass(frozen=True)
class Plan:
    head: str
    source: str
    archive: str
    raw: str
    summary: str
    target: str | None
    before: str
    addition: str
    cost: str

    def preview(self):
        digest = hashlib.sha256(self.raw.encode()).hexdigest()
        lines = [self.summary, f"SHA-256 {digest}", f"{self.source} → {self.archive}"]
        if self.target:
            if self.target == "profile.md":
                lines.append("Warning, profile.md loads across projects.")
            lines += [self.cost, f"Append to {self.target}", "Content to append",
                      *("+" + line for line in self.addition.splitlines())]
        else:
            lines += ["Reject and archive this handoff. Approved memory stays unchanged", self.raw]
        return "\n".join(lines)


def prepare(root, key, target):
    head = clean_head(root)
    r = resolve(root, key)
    if r.path.parent != root / INBOX:
        raise ValueError("Already archived. Cannot review twice")
    source = str(r.path.relative_to(root))
    tracked(root, source, r.raw)
    folder = vault.PROMOTED if target is not None else vault.REJECTED
    archive = f"{folder}/{r.path.name}"
    tracked(root, archive, None)
    before = addition = cost = ""
    if target is not None:
        p = r.post
        if target not in ("profile.md", f"projects/{p['project']}.md"):
            raise ValueError("Choose profile.md or the matching projects/<project-id>.md")
        dest = root / target
        if dest.parent.is_symlink() or dest.is_symlink():
            raise ValueError("Approved memory cannot be a symlink")
        if dest.exists():
            before = safe_text(vault.load_text(dest))
        tracked(root, target, before if dest.exists() else None)
        if r.key in before:
            raise ValueError("Source already promoted")
        body, marker, _ = r.post.content.rpartition("\n" + vault.FACTS + "\n")
        if not marker:
            raise ValueError("Unrecognized facts section")
        prefix = "\n\n" if before and not before.endswith("\n") else "\n" if before else ""
        addition = (prefix + f"## {p['created'].date()} · {p['project']} · {p['author']}\n"
                    f"Source [{r.key}]({'' if target == 'profile.md' else '../'}{archive})\n\n"
                    + re.sub(r"^## ", "### ", body.rstrip(), flags=re.M) + "\n")
        safe_text(before + addition)
        if len((before + addition).encode()) > 262144:
            raise ValueError("Append would exceed the 256 KiB limit")
        cost = context.promotion_cost(root, p["project"], target, before + addition)
    return Plan(head, source, archive, r.raw, r.summary(root), target, before, addition, cost)


def commit(root, plan):
    """Construct only the reviewed tree. A failed build leaves the real index untouched."""
    additions = {plan.archive: plan.raw}
    if plan.target:
        additions[plan.target] = plan.before + plan.addition
    action = "Promote" if plan.target else "Reject"
    return commit_changes(root, plan.head, additions, f"{action} {plan.source}", plan.source)


def commit_changes(root, head, additions, message, remove=None):
    with TemporaryDirectory(dir=root / ".git") as temp:
        index = Path(temp) / "index"
        git(root, "read-tree", head, index=index)
        if remove:
            git(root, "update-index", "--force-remove", "--", remove, index=index)
        for name, data in additions.items():
            blob = git(root, "hash-object", "-w", "--stdin", stdin=data).stdout.strip()
            git(root, "update-index", "--add", "--cacheinfo", "100644", blob, name, index=index)
        tree = git(root, "write-tree", index=index).stdout.strip()
        revision = git(root, "-c", "user.name=mem", "-c", "user.email=mem@localhost",
                       "commit-tree", tree, "-p", head,
                       "-m", message).stdout.strip()

    if clean_head(root) != head:
        raise ValueError("HEAD changed during review. Preview again")
    git(root, "merge", "--ff-only", "--no-edit", revision)
    if clean_head(root) != revision:
        raise ValueError("Unexpected state after local review. Check the vault. Nothing pushed")
    return revision


def destination(root):
    """Only a single, unambiguous origin can be offered for review."""
    if "origin" not in git(root, "remote").stdout.split():
        return None
    fetch = git(root, "remote", "get-url", "--all", "origin").stdout.splitlines()
    push = git(root, "remote", "get-url", "--push", "--all", "origin").stdout.splitlines()
    if len(push) != 1 or push != fetch or not push[0]:
        raise ValueError("Check origin fetch and push URLs or use --local")
    url = push[0]
    if (re.search(r"(?i)^[a-z][a-z0-9+.-]*://[^/]*@", url)
            and not re.match(r"^ssh://git@", url)) or "?" in url or "#" in url:
        raise ValueError("Remote URL may contain credentials. Display and push blocked")
    return safe_text(url)


def verify_base(root, head):
    refs = gitsync.network(root, "ls-remote", "--heads", "origin", "refs/heads/main")
    if refs is None or refs.returncode:
        raise ValueError("Remote verification failed before commit. Retry later or use --local")
    if refs.stdout.strip() != f"{head}\trefs/heads/main":
        raise ValueError("Local and remote main differ. No commit made. Inspect and sync before review")


def decide(key, target, local, confirm):
    root = config.vault()
    with gitsync.locked(root):
        plan = prepare(root, key, target)
        remote = None if local else destination(root)
    action = f"Commit and push to origin/main ({remote})" if remote else "Commit to local main only"
    if not confirm(plan.preview(), action):
        return "Cancelled. Memory unchanged"

    with gitsync.locked(root):
        if config.vault() != root or (not local and destination(root) != remote):
            raise ValueError("Settings or remote changed. Preview again")
        if remote:
            verify_base(root, plan.head)
        if prepare(root, key, target) != plan:
            raise ValueError("Handoff, target or commit changed. Preview again")
        revision = commit(root, plan)
        result = f"Archived at {plan.archive}. Local commit {revision[:12]}"
        if not remote:
            return result + ". No push. Automatic sync skips review commits"
        if destination(root) == remote:
            push = gitsync.network(root, "push", "--no-follow-tags", "--porcelain",
                                   "origin", f"{revision}:refs/heads/main")
            if push is not None and not push.returncode:
                return result + ". Pushed to origin/main"
        raise ValueError(result + ". Push unconfirmed. In the vault run git fetch origin and "
                         "git log --oneline origin/main..main. Verify before pushing manually. Do not review twice")
