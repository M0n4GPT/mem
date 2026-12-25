# Use Mem from an agent

[Home](../README.md) · [Handoffs](handoffs.md) · [Developing Mem](../AGENTS.md)

These optional skills target the v0.7.0 CLI. The v0.7.0 download predates the skills. Use a reviewed, fixed source snapshot containing [mem-load](../skills/mem-load/SKILL.md) and [mem-save](../skills/mem-save/SKILL.md). Future full source snapshots include the skill directories. Installing the Python CLI alone does not install them.

| Explicit selection | Behavior |
| --- | --- |
| `/mem-load` in Claude Code or `$mem-load` in Codex | Read the linked project's local context. Summarize decisions and next steps. No sync or archive search. |
| `/mem-save` in Claude Code or `$mem-save` in Codex | Preview one handoff. Wait for confirmation before writing. Import to the inbox, which may sync immediately. |

## Working across devices

`mem-load` reads a local snapshot. It never checks the remote, so another device may have newer work. Before loading, review pending handoffs and the configured destination. If you want to exchange changes, run `mem sync` yourself, check that it succeeded, then invoke the skill. Sync can also push unreviewed handoffs. If you cannot share those changes, skip sync and treat the snapshot as potentially outdated.

## Before use

1. Use an authorized device and a [linked project](install.md#connect-a-project). Keep personal vaults off work devices. Check what the host model is allowed to see. Saving a handoff can send the text and Git metadata to the configured remote before review. The preview and confirmation are instructions for the agent. The CLI import itself does not prompt.
2. Copy each complete skill directory, including `agents/openai.yaml`, from a reviewed snapshot to `~/.claude/skills/` for Claude Code or `~/.agents/skills/` for Codex. Alternatively, link each directory to an immutable release checkout. Avoid live development branches. Inspect existing destinations before replacing them.
3. Start a fresh session and verify the client lists both skills. Client versions differ. Claude Code uses `disable-model-invocation: true` and Codex uses `policy.allow_implicit_invocation: false`. If your client ignores those settings, remove the installed copies and use manual exchange.

The controls govern skill selection. They cannot prevent a host with shell access from calling the CLI directly. They grant no extra file access. A remote session without your CLI and vault can use [Markdown exchange](handoffs.md#move-between-apps).

## Testing with Antigravity CLI

[Antigravity CLI](https://antigravity.google/docs/skills/) also discovers skills under `~/.agents/skills/`. A global Codex installation can therefore expose both skills to another client. Google documents automatic activation and manual slash commands. Do not assume it honors the Claude Code or Codex settings above. The `disable-slash-command` setting hides manual invocation and still allows automatic use.

For a compatibility check, use a disposable environment with a separate home, a synthetic project and a local-only vault. Put the two directories under the test project's `.agents/skills/`. If either skill activates without explicit selection, stop the test and remove those copies. Use manual Markdown exchange where explicit selection cannot be enforced.

## Check a new client

Use a disposable linked project and a local-only test vault. Discuss a handoff without selecting a skill and verify neither runs. Explicitly select load, then select save and decline the preview. Check that the inbox is unchanged. Select save again, approve a synthetic example and verify one new entry with `mem inbox`. In a new session select load and verify the next step. Review the actual tool calls as well as the answer.

Keep CLI examples in inline code or shell blocks so CI can check them against the current command definitions.
