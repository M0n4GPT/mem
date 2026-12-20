from pathlib import Path
import re
import subprocess
import sys
import typer
from . import config

app = typer.Typer(no_args_is_help=True, pretty_exceptions_show_locals=False,
                  rich_markup_mode="rich" if sys.stderr.isatty() else None,
                  help="Save, review and share project handoffs in a separate Git vault.")


def invoke(fn, *args):
    try:
        return fn(*args)
    except (OSError, KeyError, subprocess.SubprocessError) as exc:
        typer.echo(f"Check paths, permissions and settings ({type(exc).__name__})", err=True)
        raise typer.Exit(1) from None
    except ValueError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from None


@app.command()
def init(path: Path, remote: str | None = None):
    """Create a local vault and optionally set origin."""
    typer.echo(invoke(config.init, path, remote))


@app.command()
def link(project_id: str):
    """Link the current Git project."""
    invoke(config.link, project_id)
    typer.echo("Linked " + project_id)


@app.command()
def sync(bootstrap: bool = False):
    """Sync inbox entries. Use --bootstrap to seed an empty remote."""
    from .gitsync import sync as synchronize
    typer.echo(invoke(synchronize, bootstrap))


def handoff_author(author: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,63}", author):
        raise typer.BadParameter(
            "Use 1–64 ASCII letters, digits or hyphens, starting with a letter or digit.",
            param_hint="--author",
        )
    return author


@app.command()
def ingest(author: str | None = typer.Option(None, "--author", help="Required in automation.")):
    """Recover a handoff using the source you specify. Ignore self-reported authorship."""
    from .ingest import ingest as process
    if author is None:
        if not all(stream.isatty() for stream in (sys.stdin, sys.stdout, sys.stderr)):
            raise typer.BadParameter("Required without a terminal.", param_hint="--author")
        author = typer.prompt("Handoff source", err=True)
    typer.echo(invoke(process, handoff_author(author)))


@app.command()
def handoff(manual: bool = False):
    """Enter a handoff interactively."""
    from .ingest import manual as record
    from .vault import HEADINGS
    if not manual:
        raise typer.BadParameter("Add --manual")
    body = "\n".join(f"## {key}\n{typer.prompt(key, default='', show_default=False)}"
                     for key in HEADINGS)
    typer.echo(invoke(record, body))


@app.command()
def context(project: str | None = None, profile: bool = False,
            clean: bool = False, budget: int = 4000,
            stats: bool = typer.Option(False, "--stats", help="Show estimated section sizes on stderr.")):
    """Preview context locally. Budget assumes four characters per token."""
    from .context import prepare, warnings
    report, parts = invoke(prepare, project, profile, clean, budget)
    messages = invoke(warnings, parts) if parts else []
    if stats:
        messages.extend(report.stats(budget))
    for message in messages:
        typer.echo(message, err=True)
    typer.echo(report.text, nl=False)


@app.command()
def run(agent: str, project: str | None = None, profile: bool = False,
        clean: bool = False, budget: int = 4000,
        batch: str | None = typer.Option(None, "--batch", help="Batch task. Use - to read from stdin"),
        allow_argv: bool = typer.Option(False, "--allow-argv", help="Allow the initial prompt in process arguments")):
    """Start read-only Codex in isolation. Only default-project batches collect handoffs automatically."""
    from .runner import run as start
    if batch == "-":
        batch = sys.stdin.read()
    raise typer.Exit(invoke(start, agent, project, profile, clean, budget, batch, allow_argv))


@app.command()
def doctor(login: bool = typer.Option(False, "--login", help="Run codex login status in the sandbox")):
    """Check project, sync, isolation and CLI options without contacting a model."""
    from .runner import doctor as check
    raise typer.Exit(invoke(check, login))


@app.command("export")
def export_file(project: str | None = None, budget: int = 4000,
                output: Path | None = None):
    """Export Markdown for a chat app. Default output goes to the terminal."""
    from . import exchange, vault
    text = invoke(exchange.export_context, project, budget)
    if output is None:
        typer.echo(text, nl=False)
        return
    target = output.resolve()
    if any(target.is_relative_to(p) for p in (invoke(config.project_root), invoke(config.vault))):
        raise typer.BadParameter("Choose a private location outside the project and vault")
    invoke(vault.publish, output, text)
    typer.echo("Export complete. Review before uploading")


@app.command("import")
def import_file(path: Path, author: str = typer.Option(..., "--author")):
    """Validate a reviewed app reply, save to the inbox and try to sync."""
    from .exchange import import_file as receive
    typer.echo(invoke(receive, path, handoff_author(author)))


@app.command()
def inbox(project: str | None = None):
    """List local inbox entries, including expired and proposed items."""
    from .review import inbox as listing
    typer.echo(invoke(listing, project))


@app.command()
def show(record_id: str):
    """Show text and status by full or unique short ID, including archived entries."""
    from .review import show as display
    typer.echo(invoke(display, record_id))


def confirm_review(preview, action):
    typer.echo(preview)
    return typer.confirm(f"{action}?", default=False)


@app.command()
def promote(record_id: str, to: str = typer.Option(..., "--to"),
            local: bool = typer.Option(False, "--local", help="Commit review locally only")):
    """Append to profile.md or the matching projects/<ID>.md and archive the source after confirmation."""
    from .review import decide
    typer.echo(invoke(decide, record_id, to, local, confirm_review))


@app.command()
def reject(record_id: str, local: bool = typer.Option(False, "--local", help="Commit review locally only")):
    """Archive a rejected handoff after confirmation. Approved memories stay unchanged."""
    from .review import decide
    typer.echo(invoke(decide, record_id, None, local, confirm_review))


@app.command("recall")
def recall(keyword: str = typer.Option(..., "--keyword", prompt="Local history keyword"),
           limit: int = typer.Option(12, min=1, max=50)):
    """Search only the local index. No model calls or Git writes."""
    from .history import search
    typer.echo(invoke(search, keyword, limit))


@app.command("history-publish")
def history_publish(omit: list[str] = typer.Option([], "--omit", help="Preference category to omit. Repeat as needed"),
                    clear: bool = typer.Option(False, "--clear", help="Preview removal of the published preference snapshot")):
    """Preview the preference diff. Confirm to commit and push."""
    from .history_review import publish

    def confirm(preview):
        typer.echo(preview)
        return typer.confirm("Commit and push these changes to the specified private repository?", default=False)

    typer.echo(invoke(publish, omit, clear, confirm))


@app.command("search")
def search_messages(
    query: str,
    role: str | None = typer.Option(None, help="Filter by user, assistant or saved."),
    since: str | None = typer.Option(None, help="First date to include (YYYY-MM-DD)."),
    until: str | None = typer.Option(None, help="Last date to include (YYYY-MM-DD)."),
    limit: int = typer.Option(10, min=1, max=50),
    offset: int = typer.Option(0, min=0, help="Number of matching rows to skip."),
    max_chars: int = typer.Option(4000, min=1024, max=64000),
    as_json: bool = typer.Option(False, "--json"),
):
    """Search imported messages locally. Match every space-separated term."""
    from .search import search
    typer.echo(invoke(search, query, role, since, until, limit, offset, max_chars, as_json))


history_app = typer.Typer(help="Read imported conversation messages by ID.")
app.add_typer(history_app, name="history")


@history_app.command("show")
def show_history(
    record_id: str,
    context: bool = typer.Option(False, "--context", help="Include linked message excerpts."),
    offset: int = typer.Option(0, min=0, help="Character offset in the selected message."),
    max_chars: int = typer.Option(8000, min=1024, max=64000),
    as_json: bool = typer.Option(False, "--json"),
):
    """Read a message from the local dialogue snapshot."""
    from .search import show
    typer.echo(invoke(show, record_id, context, offset, max_chars, as_json))
