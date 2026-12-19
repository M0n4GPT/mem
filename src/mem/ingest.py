"""Recoverable local handoff, with the same lock as sync."""
from datetime import datetime, timedelta
import hashlib
import os
import uuid

import frontmatter
from . import config, facts, gitsync, vault
from .scan import scan
from .session import checkout


def quarantine(local, src, reason):
    rejected = config.directory(local / "rejected")
    target = rejected / f"{uuid.uuid4().hex}.md"
    os.replace(src, target)
    if target.is_file() and not target.is_symlink() and target.stat().st_nlink == 1:
        target.chmod(0o600)
    raise ValueError(f"{reason}. Moved to .mem/rejected/{target.name}")


def ingest(author, now=None):
    with checkout(recover=True):
        return _ingest(author, now)


def _ingest(author, now=None):
    root = config.vault()
    project = config.project_root()
    if project.is_relative_to(root) or root.is_relative_to(project):
        raise ValueError("Keep the project and vault separate")
    binding = config.read(project / ".mem.toml")["project"]
    local = config.directory(project / ".mem")
    src = config.directory(local / "outbox") / "handoff.md"
    with gitsync.locked(root):
        if not src.exists() and not src.is_symlink():
            return "No handoff found. Use mem handoff --manual to add one"
        if src.is_symlink() or not src.is_file() or src.stat().st_nlink != 1:
            raise ValueError("Unsafe handoff path. Access denied")
        config.directory(root / "inbox")
        try:
            raw = vault.load_text(src)
            scan(raw)
            post = vault.parse(raw, project=binding, author=author)
        except UnicodeError:
            quarantine(local, src, "UTF-8 required")
        except ValueError as exc:
            quarantine(local, src, str(exc))
        digest = hashlib.sha256(raw.encode()).hexdigest()
        stem = post["created"].strftime("%Y%m%dT%H%M%SZ")
        name = f"inbox/{stem}-{author}-{digest[:16]}.md"
        dest = root / name
        for folder in (vault.PROMOTED, vault.REJECTED):
            archived = vault.record_directory(root, folder) / dest.name
            if archived.exists() or archived.is_symlink():
                saved = vault.parse(vault.load_text(archived), stored=True,
                                    project=binding, author=author)
                if saved["digest"] != digest or vault.load_text(src) != raw:
                    raise ValueError("Archived handoff conflict. Local file kept")
                src.unlink()
                return "Handoff already archived. Duplicate skipped"
        if dest.exists() or dest.is_symlink():
            saved = vault.load_text(dest)
            gitsync.verify(root, name, saved)
            if vault.parse(saved, stored=True)["digest"] != digest:
                raise ValueError("File ID conflict")
        else:
            head, branch, snapshot = facts.collect(project)
            try:
                vault.parse(raw, now=now or datetime.now(vault.UTC))
                post.metadata.update(git_head=head, branch=branch, digest=digest)
                post.content += f"\n\n{vault.FACTS}\n{snapshot}"
                text = frontmatter.dumps(post) + "\n"
                scan(text)
                vault.parse(text, stored=True)
                if len(text.encode()) > 262144:
                    raise ValueError("Record too large")
            except ValueError as exc:
                quarantine(local, src, str(exc))
            gitsync.authorize(root, name, text)
            vault.publish(dest, text)
            gitsync.verify(root, name, vault.load_text(dest))
        if vault.load_text(src) != raw:
            raise ValueError("Handoff changed. New version preserved")
        src.unlink()
        return f"{name}. {gitsync.sync_locked(root)}"


def manual(body):
    with checkout() as binding:
        return record(body, "manual", binding)


def record(body, author, binding):
    """Caller holds the checkout lock. Write host metadata only."""
    project = config.project_root()
    if config.read(project / ".mem.toml")["project"] != binding:
        raise ValueError("Project link changed")
    now = datetime.now(vault.UTC)
    post = frontmatter.Post(body, project=binding, type="working", status="unverified",
                            author=config.identifier(author), created=now, expires=now+timedelta(days=7))
    out = config.directory(config.directory(project / ".mem") / "outbox")
    vault.publish(out / "handoff.md", frontmatter.dumps(post))
    return _ingest(author)
