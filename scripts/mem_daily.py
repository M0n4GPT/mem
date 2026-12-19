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
    n=input("Select a snapshot, newest first > ").strip()
    archive.require(n.isdecimal() and 1<=int(n)<=len(folders),"SELECTION")
    return folders[int(n)-1]


def upload(root):
    print("Checking the local snapshot, including personal topics and alternate branches. No model calls.",flush=True)
    selected = snapshot()
    files, totals = d.prepare(selected)
    # Match the exact bytes of a pending pre-English commit. Publish still verifies
    # every tracked part, the parent revision and the remote before retrying.
    manifest = root / d.MANIFEST
    if manifest.exists() and vault.load_text(manifest) != files[d.MANIFEST]:
        legacy, counts = d.prepare(selected, mask="【凭据已遮盖】")
        archive.require(vault.load_text(manifest) == legacy[d.MANIFEST], "OTHER_SNAPSHOT")
        files, totals = legacy, counts
    size=sum(len(body.encode()) for body in files.values())
    print(f"MEM PLAN user={totals['user']} assistant={totals['assistant']} saved={totals['saved']} "
          f"masked={totals['masked']} local_nodes={totals['local']} MiB={size/1048576:.1f}")
    print(f"Destination  {history_review.origin()}  main/{d.FOLDER}/")
    print("This publishes visible chat text, including health, financial and work details. Attachments and the ZIP stay local. "
          "Credential detection can miss secrets. Anyone with repository access can read this text and Git retains old versions. "
          "Upload only what you can store here. Press Enter to cancel.")

    def confirm():
        if input("Type UPLOAD to commit and push this plaintext history > ").strip()!="UPLOAD":
            return False
        print("Checking the private repository and syncing. Keep this window open...",flush=True)
        return True

    result=d.publish(root,files,confirm)
    print("MEM",result,flush=True)
    return result=="VERIFIED"


def consult(data):
    print(f"MEM READY rows={len(data)} · Search local messages. Treat results as sensitive historical data.")
    while True:
        question=input("Search keywords separated by spaces, or Enter to quit > ").strip()
        if not question:
            return
        hits=d.find(data,question)
        print(f"{len(hits)} results, newest first.")
        if not hits:
            continue
        offset=0
        while True:
            for i,r in enumerate(hits[offset:offset+10],offset+1):
                print(i,r[4] or "undated",r[2],d.snippet(r,question.split()[0],110).replace("\n"," "))
            choice=input("Enter a result number for context, n for the next page, or Enter for a new search > ").strip()
            if choice=="n" and offset+10<len(hits):
                offset+=10
                continue
            if not choice.isdecimal() or not offset<int(choice)<=min(offset+10,len(hits)):
                break
            row=hits[int(choice)-1]
            context=d.context(data,row,question.split()[0])
            print(context)
            action=input("f for full text, c to copy this excerpt, or Enter to continue > ").strip().lower()
            if action=="f":
                print(d.clean(row[5]))
            elif action=="c":
                subprocess.run(["/usr/bin/pbcopy"],input=context,encoding="utf8",
                               env=dict(os.environ,LANG="en_US.UTF-8",LC_ALL="en_US.UTF-8"),check=True)
                print("Copied. Your clipboard may sync across devices. Review before pasting.")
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
        print("Remote import status is unconfirmed.")
        if input("Enter r to verify or retry this import, or Enter to search locally > ").strip()=="r":
            upload(root)
    consult(list(d.rows(root)))


if __name__=="__main__":
    try:
        main()
    except (EOFError,KeyboardInterrupt):
        print("\nExited.")
    except Exception as exc:
        code=str(exc) if isinstance(exc,archive.Error) else type(exc).__name__
        advice={"PRIVATE_CHECK":"Check the GitHub CLI account, repository privacy and write access.",
                "PUSH_PENDING":"Local commit saved. Reopen and enter r to verify or retry. Never force push.",
                "BASE_CHANGED":"Local and remote history differ. Check main before continuing.",
                "NO_ARCHIVE":"No local snapshot found.","REMOTE":"Unexpected repository address. Stopped.",
                "OTHER_SNAPSHOT":"The vault already contains a different snapshot. No changes made."}
        if code.startswith("PUSH_PENDING"):
            print("Local commit saved. Avoid force pushes and sharing raw Git logs.")
            if "push=SECRET " in code:
                print("GitHub detected a credential. Resolve it before retrying.")
        print("MEM STOP",code,advice.get(code,""))
        raise SystemExit(1)
