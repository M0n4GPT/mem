# Search your ChatGPT history on macOS

For terminal search, role and date filters, and JSON output, see [Search imported messages](search.md).

[Home](../README.md) · [Project handoffs](handoffs.md) · [Privacy](../SECURITY.md)

Choose **Browse** to look up messages in a local archive. Choose **Mem** to publish a searchable text snapshot to your private GitHub vault. Both routes keep the original ZIP on your Mac. Neither route calls a model.

## First installation

Download the [full release ZIP](install.md#get-a-release). The Mac launchers require the dedicated Setup environment. If you already use it, [upgrade in place](#upgrading-from-the-earlier-mac-setup). If you configured a separate CLI vault, keep that configuration intact and check the [installation choices](install.md#choose-one-installation) first.


Keep the extracted source folder intact. Run launchers from a trusted copy on an authorized device. You need Git, a GitHub account, a private repository named `agent-memory` and permission to install dependencies. Setup uses uv, GitHub CLI and Codex CLI. It can offer verified downloads for missing tools. The optional standalone index scripts need Python 3.11+ on PATH.

1. Use an existing private vault you own with `INDEX.md` and `profile.md` on `main`. For a new vault, create an **empty private** GitHub repository called `agent-memory` without a README. The following commands create two blank files on its main branch. Run them only for that new repository, after authenticating GitHub CLI and configuring Git HTTPS access.

   ```sh
   gh auth status --hostname github.com
   owner=$(gh api --hostname github.com user --jq .login)
   gh repo view "$owner/agent-memory" --json nameWithOwner,visibility
   ```

   Verify the owner and `PRIVATE` before continuing.

   ```sh
   (
     set -eu
     seed=$(mktemp -d)
     git init -b main "$seed"
     cd "$seed"
     printf '# INDEX\n' > INDEX.md
     printf '# profile\n' > profile.md
     git add INDEX.md profile.md
     git -c user.name=mem -c user.email=mem@localhost commit -m "Initialize memory vault"
     git remote add origin "https://github.com/$owner/agent-memory.git"
     git push origin main
   )
   ```

2. Open `macOS/Setup.command`. This clones the vault into `~/MemPersonal/agent-memory`, installs the CLI and links `~/MemPersonal/pilot` to project `personal`. Check for `READY`. Setup stops if the installation or configuration already exists.
3. Open `macOS/Archive.command`. Drag the original ChatGPT export ZIP into Terminal. Confirm local storage. The copy and ledger live under `~/Library/Application Support/MemLocal/archives/`. They can contain credentials, attachments and private information. Keep the directory out of cloud sync.
4. Open `macOS/Browse.command` to search locally by keyword or record ID. This reads the archive without sharing it. You can stop here.

## Optional private GitHub copy

Open `Mem.command` in the source root. On first import it reads the saved snapshot. You do not need to drag in the ZIP again. Check the account, destination, message counts and estimated size.

> Typing `UPLOAD` commits and pushes visible user and assistant text, alternate branches and supported saved-memory text to `imports/dialogues-v1/`. This may include highly sensitive material. Automatic masking can miss credentials. The local classification filter does **not** limit this upload. Press Enter to cancel.

`MEM VERIFIED` means the remote revision matched the local import at verification time. `MEM READY rows=…` counts local searchable message rows, including assistant replies. It does not count approved facts or confirm a fresh network check.

| At the prompt | What happens |
| --- | --- |
| `travel budget` | Find messages containing both terms, ignoring case. Recent dates appear first. |
| Result number | Read the selected message with nearby context from its conversation. |
| `n` | Show the next page when available. |
| `f` or `c` after selecting a result | Read full text or copy the displayed excerpt. Review before pasting. Clipboard sync can cross devices. |
| Enter | Return to search or quit from the keyword prompt. |

If a push is unconfirmed, reopen Mem and enter `r` to check or retry the same batch. Select the original snapshot if prompted. Never force push. If GitHub detected a credential, stop retrying and revoke it first.

## Add something new

The search box only searches. To save a new decision, open Terminal and use the linked personal project.

```sh
export PATH="$HOME/MemPersonal/bin:$PATH"
cd "$HOME/MemPersonal/pilot"
mem handoff --manual
mem inbox
```

[Review the handoff](handoffs.md#save-and-review) before promoting it. Mem does not automatically merge a later ZIP into the published snapshot. A newer archive can be browsed locally. The current import refuses to overwrite a different snapshot.

## Other Mac tools

All of these launchers live under `macOS/`. The core search workflow needs no classification.

| Launchers | Purpose |
| --- | --- |
| Inspect, Index, Search | Inspect an export, build a filtered local index, or search it. `mem recall` uses this separate index. Rebuilding replaces the index. |
| Analyze, Preview, Explore | Inspect local counts, examples and recurring words. Language-specific rules have limited coverage, especially outside Chinese. |
| Catalog, Review | Preview excerpts for optional Codex labeling, then inspect a local dossier with source references. |
| Distill | Preview selected index excerpts and send confirmed batches to Codex for a local draft. |
| Topics | Preview selected topic names. `PUBLISH` appends them to `projects/personal.md` and pushes them. |
| Check, Network, Relay | Test isolation offline, compare network access, or run a synthetic handoff exercise. Network and Relay ask before external checks. Relay can use two real Codex sessions. |

Catalog and Distill may consume quota. Review every selection before sending. A label or assistant reply can be wrong. `mem history-publish` separately previews a replacement preference snapshot. Missing or omitted categories disappear from the current file after confirmation. Git retains earlier versions.

## Upgrading from the earlier Mac setup

Keep your existing vault, archives and settings. Use the new source folder for launchers. From its root, with uv installed, update only the dedicated environment after checking `~/MemPersonal/venv` is your existing Mem installation.

```sh
UV_PROJECT_ENVIRONMENT="$HOME/MemPersonal/venv" uv sync --locked --no-dev --no-editable
cd "$HOME/MemPersonal/pilot"
"$HOME/MemPersonal/bin/mem" doctor
```

Do not rerun Setup or reupload an already verified archive. The old numbered Mac launchers now have descriptive names in `macOS/`. The daily launcher is still `Mem.command`.
