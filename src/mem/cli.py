from pathlib import Path
import subprocess
import typer
from . import config

app = typer.Typer(pretty_exceptions_show_locals=False)


def invoke(fn, *args):
    try:
        return fn(*args)
    except (OSError, KeyError, subprocess.SubprocessError) as exc:
        typer.echo(f"操作失败，请检查路径、权限和配置 ({type(exc).__name__})", err=True)
        raise typer.Exit(1) from None
    except ValueError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from None


@app.command()
def init(path: Path, remote: str | None = None):
    """初始化本机记忆库，按需关联 origin。"""
    typer.echo(invoke(config.init, path, remote))


@app.command()
def link(project_id: str):
    """绑定当前 Git 项目。"""
    invoke(config.link, project_id)
    typer.echo("已绑定 " + project_id)


@app.command()
def sync(bootstrap: bool = False):
    """同步 inbox。首次向空远端推送空白模板时加 --bootstrap。"""
    from .gitsync import sync as synchronize
    typer.echo(invoke(synchronize, bootstrap))


@app.command()
def ingest(author: str = typer.Option(..., "--author", prompt="交接来源")):
    """恢复交接。由用户指定实际来源，不信任文件自述。"""
    from .ingest import ingest as process
    typer.echo(invoke(process, author))


@app.command()
def handoff(manual: bool = False):
    """通过交互输入补录交接。"""
    from .ingest import manual as record
    from .vault import HEADINGS
    if not manual:
        raise typer.BadParameter("请加 --manual")
    body = "\n".join(f"## {key}\n{typer.prompt(key, default='', show_default=False)}"
                     for key in HEADINGS)
    typer.echo(invoke(record, body))


@app.command()
def context(project: str | None = None, profile: bool = False,
            clean: bool = False, budget: int = 4000):
    """预览本地上下文，预算按每四字符一个 token 粗估。"""
    from .context import build
    typer.echo(invoke(build, project, profile, clean, budget), nl=False)


@app.command()
def run(agent: str, project: str | None = None, profile: bool = False,
        clean: bool = False, budget: int = 4000,
        batch: str | None = typer.Option(None, "--batch", help="批处理任务，传 - 从标准输入读取"),
        allow_argv: bool = typer.Option(False, "--allow-argv", help="允许交互首条提示出现在进程参数中")):
    """在独立目录启动只读 Codex。仅默认项目批处理自动接收交接。"""
    import sys
    from .runner import run as start
    if batch == "-":
        batch = sys.stdin.read()
    raise typer.Exit(invoke(start, agent, project, profile, clean, budget, batch, allow_argv))


@app.command()
def doctor(login: bool = typer.Option(False, "--login", help="在沙箱内运行 codex login status")):
    """本地检查项目、同步状态、隔离与 CLI 参数，不请求模型。"""
    from .runner import doctor as check
    raise typer.Exit(invoke(check, login))


@app.command("export")
def export_file(project: str | None = None, budget: int = 4000,
                output: Path | None = None):
    """导出本地 Markdown 给聊天 App。默认输出到终端。"""
    from . import exchange, vault
    text = invoke(exchange.export_context, project, budget)
    if output is None:
        typer.echo(text, nl=False)
        return
    target = output.resolve()
    if any(target.is_relative_to(p) for p in (invoke(config.project_root), invoke(config.vault))):
        raise typer.BadParameter("请选择项目和 vault 之外的私有位置")
    invoke(vault.publish, output, text)
    typer.echo("导出完成，请先审阅再上传")


@app.command("import")
def import_file(path: Path, author: str = typer.Option(..., "--author")):
    """导入已审阅的 App 回复，校验后入 inbox 并尝试同步。"""
    from .exchange import import_file as receive
    typer.echo(invoke(receive, path, author))


@app.command()
def inbox(project: str | None = None):
    """列出本地待审核记录，包括过期和 proposed 记录。"""
    from .review import inbox as listing
    typer.echo(invoke(listing, project))


@app.command()
def show(record_id: str):
    """显示交接原文及状态。可用完整 ID 或唯一短 ID，也可查归档。"""
    from .review import show as display
    typer.echo(invoke(display, record_id))


def confirm_review(preview, action):
    typer.echo(preview)
    return typer.confirm(f"确认{action}？", default=False)


@app.command()
def promote(record_id: str, to: str = typer.Option(..., "--to"),
            local: bool = typer.Option(False, "--local", help="只做本地审核提交")):
    """确认后追加到 profile.md 或所属 projects/<ID>.md，并归档原文。"""
    from .review import decide
    typer.echo(invoke(decide, record_id, to, local, confirm_review))


@app.command()
def reject(record_id: str, local: bool = typer.Option(False, "--local", help="只做本地审核提交")):
    """确认后拒绝交接，归档原文并保留正式记忆。"""
    from .review import decide
    typer.echo(invoke(decide, record_id, None, local, confirm_review))


@app.command("recall")
def recall(keyword: str = typer.Option(..., "--keyword", prompt="本机历史关键词"),
           limit: int = typer.Option(12, min=1, max=50)):
    """只搜索本机历史索引，不加载到模型或 Git。"""
    from .history import search
    typer.echo(invoke(search, keyword, limit))


@app.command("history-publish")
def history_publish(omit: list[str] = typer.Option([], "--omit", help="本批排除的偏好类别，可重复"),
                    clear: bool = typer.Option(False, "--clear", help="预览清空已发布偏好快照")):
    """预览个人偏好整批差异，确认后提交并推送。"""
    from .history_review import publish

    def confirm(preview):
        typer.echo(preview)
        return typer.confirm("确认将以上更改提交并推送至指定私库？", default=False)

    typer.echo(invoke(publish, omit, clear, confirm))
