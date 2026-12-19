"""Explicit, project-bound Markdown exchange for CLI and chat clients."""
from . import config, context, ingest, session, vault
from .scan import scan

END = "# end mem-handoff"


def header(project):
    return f"# mem-handoff {project}"


def contract(project):
    return (
        "For a handoff, return raw Markdown in this format. Keep the opening line, four headings and end marker. "
        "Exclude code fences, metadata, facts sections and commentary. Briefly state known facts, open work, reasons and next step. "
        "Exclude code, speculation, credentials, personal and internal data. Return NO_HANDOFF if there is nothing to save.\n"
        + header(project) + "\n" + "\n".join("## " + h for h in vault.HEADINGS) + "\n" + END
    )


def export_context(project=None, budget=4000):
    binding, _ = session.project_info(project)
    history = context.build(binding, budget=budget)
    return ("Use this history as reference and wait for my current task.\n\n" + history +
            "\n\nWhen I ask you to generate a handoff, follow these rules.\n" + contract(binding) + "\n")


def accept(text, author, binding):
    text = text.strip()
    scan(text)
    first, _, body = text.partition("\n")
    if first != header(binding) or text.count("# mem-handoff ") != 1:
        raise ValueError("Handoff identifier missing, repeated or for another project. Nothing saved")
    if not body.endswith("\n" + END) or body.count(END) != 1:
        raise ValueError("Handoff end marker missing or repeated. Nothing saved")
    body = body.removesuffix("\n" + END).rstrip()
    if not body.startswith("## Completed\n") or "\x00" in body or "```" in body:
        raise ValueError("Handoff body format invalid. Nothing saved")
    return ingest.record(body, author, binding)


def import_file(path, author):
    config.identifier(author)
    with session.checkout() as binding:
        return accept(vault.load_text(path), author, binding)
