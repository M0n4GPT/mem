"""Explicit, project-bound Markdown exchange for CLI and chat clients."""
from . import config, context, ingest, session, vault
from .scan import scan

END = "# end mem-handoff"


def header(project):
    return f"# mem-handoff {project}"


def contract(project):
    return (
        "需要交接时，仅返回以下格式的 Markdown 原文，保留首行、四个标题及最后一行结束标记。"
        "不要添加代码围栏、元数据、事实区或附言。只填简短的已知事实、待办、决策原因和下一步。"
        "禁止代码、猜测、凭据、隐私和内部信息。没有交接内容请回复 NO_HANDOFF。\n"
        + header(project) + "\n" + "\n".join("## " + h for h in vault.HEADINGS) + "\n" + END
    )


def export_context(project=None, budget=4000):
    binding, _ = session.project_info(project)
    history = context.build(binding, budget=budget)
    return ("请将下方历史作为参考，等我给出当前任务。\n\n" + history +
            "\n\n当我说「生成交接」时，请按以下规则输出。\n" + contract(binding) + "\n")


def accept(text, author, binding):
    text = text.strip()
    scan(text)
    first, _, body = text.partition("\n")
    if first != header(binding) or text.count("# mem-handoff ") != 1:
        raise ValueError("交接标识缺失、重复或项目不符，未入库")
    if not body.endswith("\n" + END) or body.count(END) != 1:
        raise ValueError("交接结束标记缺失或多余，未入库")
    body = body.removesuffix("\n" + END).rstrip()
    if not body.startswith("## Completed\n") or "\x00" in body or "```" in body:
        raise ValueError("交接正文格式不符，未入库")
    return ingest.record(body, author, binding)


def import_file(path, author):
    config.identifier(author)
    with session.checkout() as binding:
        return accept(vault.load_text(path), author, binding)
