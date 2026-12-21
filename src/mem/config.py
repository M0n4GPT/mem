"""Trusted machine configuration and untrusted project binding."""
import json
import os
import re
import subprocess
import tomllib
from pathlib import Path


def git(root, *args, check=True, index=None, stdin=None, timeout=45):
    env = {k: v for k, v in os.environ.items() if k not in
           {"GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE",
            "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES"}}
    if index is not None:
        env["GIT_INDEX_FILE"] = str(index)
    # Keep inherited pipes and graphical credential prompts out of automation.
    env.update(GIT_TERMINAL_PROMPT="0", GIT_ASKPASS="/usr/bin/false",
               GCM_INTERACTIVE="never", SSH_ASKPASS_REQUIRE="never", LC_ALL="C")
    p = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True,
                       stdin=subprocess.DEVNULL if stdin is None else None, input=stdin,
                       timeout=timeout, env=env)
    if check and p.returncode:
        raise ValueError(f"Git {args[0]} failed. Check the repository and Git settings")
    return p


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}", value):
        raise ValueError("Invalid project or author ID")
    return value


def directory(path):
    if path.is_symlink():
        raise ValueError("Directory cannot be a symlink")
    path.mkdir(mode=0o700, exist_ok=True)
    return path


def config_file():
    return Path.home() / ".config/mem/config.toml"


def read(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Invalid or missing configuration")
    with path.open("rb") as f:
        return tomllib.load(f)


def vault():
    root = Path(read(config_file())["vault"])
    if (not root.is_absolute() or root.resolve() != root or not (root / ".git").is_dir()
            or (root / ".git").is_symlink()):
        raise ValueError("Invalid vault path")
    return root


def save(path, key, value):
    if path.exists() or path.is_symlink():
        if read(path).get(key) != value:
            raise ValueError("Conflicting configuration")
        return
    with path.open("x") as f:
        f.write(f"{key} = {json.dumps(value, ensure_ascii=False)}\n")


def init(path, remote=None):
    root = path.expanduser().resolve()
    config = config_file()
    if config.exists() and read(config).get("vault") != str(root):
        raise ValueError("Another vault is already configured")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not any(root.iterdir()):
        git(root, "init", "-q", "-b", "main")
        for name in ("INDEX", "profile"):
            (root / f"{name}.md").write_text(f"# {name}\n")
        git(root, "add", "INDEX.md", "profile.md")
        git(root, "-c", "user.name=mem", "-c", "user.email=mem@localhost",
            "commit", "-qm", "Initialize memory vault")
    if (not (root / ".git").is_dir() or (root / ".git").is_symlink()
            or any(not p.is_file() or p.is_symlink()
                   for p in (root / "INDEX.md", root / "profile.md"))):
        raise ValueError("Nonempty directory is not a compatible vault")
    for name in ("inbox", "projects"):
        directory(root / name)
    if remote:
        old = git(root, "remote", "get-url", "origin", check=False)
        if old.returncode:
            git(root, "remote", "add", "origin", remote)
        elif old.stdout.strip() != remote:
            raise ValueError("Existing origin points elsewhere")
    config.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    save(config, "vault", str(root))
    return root


def project_root():
    return Path(git(Path.cwd(), "rev-parse", "--show-toplevel").stdout.strip()).resolve()


def link(project):
    root = project_root()
    identifier(project)
    v = vault()
    if v.is_relative_to(root) or root.is_relative_to(v):
        raise ValueError("Keep the project and vault separate")
    if git(root, "ls-files", "--", ".mem", ".mem.toml").stdout:
        raise ValueError("This project already tracks memory files")
    binding = root / ".mem.toml"
    if binding.exists() and read(binding).get("project") != project:
        raise ValueError("Project already linked to another ID")
    exclude = Path(git(root, "rev-parse", "--path-format=absolute", "--git-path",
                       "info/exclude").stdout.strip())
    if exclude.is_symlink() or exclude.parent.is_symlink():
        raise ValueError("Unsafe exclude path")
    exclude.parent.mkdir(exist_ok=True)
    lines = exclude.read_text().splitlines() if exclude.exists() else []
    for pattern in ("/.mem/", "/.mem.toml"):
        if pattern not in lines:
            with exclude.open("a") as f:
                f.write(f"\n{pattern}\n")
    for item in (".mem/outbox/handoff.md", ".mem.toml"):
        if git(root, "check-ignore", "-q", "--", item, check=False).returncode:
            raise ValueError("Ignore rules overridden")
    directory(directory(root / ".mem") / "outbox")
    save(binding, "project", project)
