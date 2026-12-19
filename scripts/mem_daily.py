"""One entry point for importing and consulting a personal text archive."""
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from mem import archive, config, dialogues as d, history_review, vault


def snapshot():
    folders = sorted((p for p in archive.root().iterdir() if archive.HEX.fullmatch(p.name)),
                     key=lambda p:p.lstat().st_mtime_ns,reverse=True)
    archive.require(folders,"NO_ARCHIVE")
    if len(folders)==1:
        return folders[0]
    for i,folder in enumerate(folders,1):
        print(i,folder.name[:12])
    n=input("选择现有快照（从新到旧）> ").strip()
    archive.require(n.isdecimal() and 1<=int(n)<=len(folders),"SELECTION")
    return folders[int(n)-1]


def upload(root):
    print("正在读取本机快照并核对来源。保留个人话题和历史分支，不调用模型。",flush=True)
    files, totals=d.prepare(snapshot())
    size=sum(len(body.encode()) for body in files.values())
    print(f"MEM PLAN user={totals['user']} assistant={totals['assistant']} saved={totals['saved']} "
          f"masked={totals['masked']} local_nodes={totals['local']} MiB={size/1048576:.1f}")
    print(f"目标  {history_review.ORIGIN}  main/{d.FOLDER}/")
    print("将一次性提交可见聊天文字，包括健康、财务、工作等私人内容。附件和原包留本机。"
          "已遮盖识别到的凭据，仍可能漏检。私库有权访问者可以阅读，Git 会保留历史。"
          "只上传允许存放在该私库的资料。回车取消。")

    def confirm():
        if input("确认提交并推送这批明文历史，输入 UPLOAD > ").strip()!="UPLOAD":
            return False
        print("核对私库并同步，请保持窗口打开…",flush=True)
        return True

    result=d.publish(root,files,confirm)
    print("MEM",result,flush=True)
    return result=="VERIFIED"


def consult(data):
    print(f"MEM READY rows={len(data)} · 本机检索。原文可能敏感，历史内容仅作参考。")
    while True:
        question=input("关键词（空格分隔多个词，直接回车退出）> ").strip()
        if not question:
            return
        hits=d.find(data,question)
        print(f"共 {len(hits)} 条。优先显示近期记录。")
        if not hits:
            continue
        offset=0
        while True:
            for i,r in enumerate(hits[offset:offset+10],offset+1):
                print(i,r[4] or "无日期",r[2],d.snippet(r,question.split()[0],110).replace("\n"," "))
            choice=input("序号查看前后文，n 下一页，回车换关键词 > ").strip()
            if choice=="n" and offset+10<len(hits):
                offset+=10
                continue
            if not choice.isdecimal() or not offset<int(choice)<=min(offset+10,len(hits)):
                break
            row=hits[int(choice)-1]
            context=d.context(data,row,question.split()[0])
            print(context)
            action=input("f 查看整条，c 复制上述片段供 Agent 使用，回车继续 > ").strip().lower()
            if action=="f":
                print(d.clean(row[5]))
            elif action=="c":
                subprocess.run(["/usr/bin/pbcopy"],input=context,encoding="utf8",
                               env=dict(os.environ,LANG="en_US.UTF-8",LC_ALL="en_US.UTF-8"),check=True)
                print("已复制所示片段。剪贴板可能跨设备同步，粘贴前请核对。")
            break


def main():
    os.umask(0o077)
    root=config.vault()
    archive.require(root==Path.home()/"MemPersonal/agent-memory","SETUP")
    d.check_target(root)
    path=root/d.MANIFEST
    if not path.exists():
        if not upload(root):
            return
    elif config.git(root,"rev-list","--count","origin/main..HEAD","--",d.FOLDER,check=False).stdout.strip()!="0":
        print("本地导入尚未确认远端状态。")
        if input("输入 r 核对或补推原批次，直接回车只查本机 > ").strip()=="r":
            upload(root)
    consult(list(d.rows(root)))


if __name__=="__main__":
    try:
        main()
    except (EOFError,KeyboardInterrupt):
        print("\n已退出。")
    except Exception as exc:
        code=str(exc) if isinstance(exc,archive.Error) else type(exc).__name__
        advice={"PRIVATE_CHECK":"请检查专用 gh 是否仍登录 M0n4GPT、私有属性及权限。",
                "PUSH_PENDING":"本机提交已保留。重新打开后输入 r 核对或补推，不要强推。",
                "BASE_CHANGED":"本机和远端不一致，已停止。请核对 main 分支。",
                "NO_ARCHIVE":"未找到现有本地快照。","REMOTE":"仓库地址与预期不一致，已停止。",
                "OTHER_SNAPSHOT":"私库已有不同版本，未覆盖。"}
        if code.startswith("PUSH_PENDING"):
            print("本机提交保留。请勿强推或粘贴 Git 原始日志。")
            if "push=SECRET " in code:
                print("GitHub 检出凭据。请停止补推，先处理凭据。")
        print("MEM STOP",code,advice.get(code,""))
        raise SystemExit(1)
