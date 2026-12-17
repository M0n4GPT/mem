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
