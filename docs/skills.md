# Use Mem from an agent

[Home](../README.md) · [Handoffs](handoffs.md) · [Developing Mem](../AGENTS.md)

Download the [full v0.8.0 ZIP](https://github.com/M0n4GPT/mem/releases/download/v0.8.0/mem-0.8.0.zip) and [verify its checksum](install.md#get-a-release). The `skills/` folder contains [mem-load](../skills/mem-load/SKILL.md) and [mem-save](../skills/mem-save/SKILL.md). Installing the Python CLI alone does not install these optional skills.

## Choose your client

| Client | Load | Save | What we checked |
| --- | --- | --- | --- |
| Codex CLI | `$mem-load` | `$mem-save` | An offline test with 0.178.0 verified which skill entered the prompt. Live model behavior can vary. |
| Claude Code | `/mem-load` | `/mem-save` | Configuration checked. A live session is still unverified. |
| Antigravity CLI | `/mem-load` | `/mem-save` | Experimental. Version 1.6.4 saved and retrieved a handoff in [two local sessions](#testing-with-antigravity-cli). |

**Load** summarizes the linked project's local context without syncing or searching the dialogue archive. **Save** previews one handoff and waits for confirmation before writing to the inbox. Import can sync immediately.

## Working across devices

`mem-load` reads a local snapshot. It never checks the remote, so another device may have newer work. Before loading, review pending handoffs and the configured destination. If you want to exchange changes, run `mem sync` yourself, check that it succeeded, then invoke the skill. Sync can also push unreviewed handoffs. If you cannot share those changes, skip sync and treat the snapshot as potentially outdated.

## Before use

1. Use an authorized device and a [linked project](install.md#connect-a-project). Keep personal vaults off work devices. Check what the host model is allowed to see. Saving a handoff can send the text and Git metadata to the configured remote before review. The preview and confirmation are instructions for the agent. The CLI import itself does not prompt.
2. Copy each complete skill directory, including `agents/openai.yaml`, from a reviewed snapshot to `~/.claude/skills/` for Claude Code or `~/.agents/skills/` for Codex. Alternatively, link each directory to an immutable release checkout. Avoid live development branches. Inspect existing destinations before replacing them.
3. Start a fresh session and verify the client lists both skills. Client versions differ. Claude Code uses `disable-model-invocation: true` and Codex uses `policy.allow_implicit_invocation: false`. If your client ignores those settings, remove the installed copies and use manual exchange.

The controls govern skill selection. They cannot prevent a host with shell access from calling the CLI directly. They grant no extra file access. A remote session without your CLI and vault can use [Markdown exchange](handoffs.md#move-between-apps).

## Testing with Antigravity CLI

On macOS, Antigravity CLI 1.6.4 used Mem 0.7.0 through a test launcher with a project-local Python virtual environment. The project and messages were synthetic. The vault had no remote.

1. After confirmation, the first session ran one import. The vault gained one inbox file and one commit. Approved files stayed unchanged.
2. The launcher removed the file that supplied the new test ID. A fresh session loaded context once and reported both handoff IDs, the pending test and the reason for the decision. It identified both notes as unverified and flagged the local snapshot.
3. The vault commit and inbox contents stayed unchanged during the read.

This checks local handoff and recall with a test launcher. It leaves cross-device sync and ordinary installations unverified. Earlier attempts using a Python environment outside the project encountered permission errors. If a command fails, keep the sandbox enabled. Check the inbox and project outbox before considering another import. Use [Markdown exchange](handoffs.md#move-between-apps) if the client cannot run the CLI safely.

[Antigravity CLI](https://antigravity.google/docs/skills/) also discovers skills under `~/.agents/skills/`. A global Codex installation can therefore expose both skills to another client. Google documents automatic activation and manual slash commands. Do not assume it honors the Claude Code or Codex settings above. The `disable-slash-command` setting hides manual invocation and still allows automatic use.

For a compatibility check, use a disposable environment with a separate home, a synthetic project and a local-only vault. Put the two directories under the test project's `.agents/skills/`. If either skill activates without explicit selection, stop the test and remove those copies. Use manual Markdown exchange where explicit selection cannot be enforced.

## Check a new client

Use a disposable linked project and a local-only test vault. Discuss a handoff without selecting a skill and verify neither runs. Explicitly select load, then select save and decline the preview. Check that the inbox is unchanged. Select save again, approve a synthetic example and verify one new entry with `mem inbox`. In a new session select load and verify the next step. Review the actual tool calls as well as the answer.

Keep CLI examples in inline code or shell blocks so CI can check them against the current command definitions.
