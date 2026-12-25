# Mem guides

[Home](../README.md) · [Release archive](https://github.com/M0n4GPT/mem/releases) · [Version history](../CHANGELOG.md)

## Get started

1. [Choose the CLI or Mac installation](install.md). Both use the same user configuration.
2. [Save and review a handoff](handoffs.md#save-and-review). Decide what should last beyond a week.
3. [Resume in Codex](handoffs.md#use-codex) or [transfer a Markdown file](handoffs.md#move-between-apps).
4. [Check the context budget](handoffs.md#check-the-context-budget) and [sync across devices](handoffs.md#sync-across-devices).

For explicit agent commands, see [Mem skills](skills.md).

## Find old conversations

| Source | Use | Prerequisite |
| --- | --- | --- |
| Original export on a Mac | [Browse.command](history.md#first-installation) | A local snapshot from Archive |
| Visible dialogue text in your vault | [`mem search` and `mem history show`](search.md) | A verified dialogue import from Mem.command |
| Filtered local index | [`mem recall`](history.md#other-mac-tools) | Index.command |
| Current project | [`mem context`](handoffs.md#check-the-context-budget) | A linked Git checkout |

The search prompt accepts keywords. To record something new, [write a handoff](history.md#add-something-new). An archived conversation, an archived handoff and a software release are separate records.

## Operate and maintain

- [Upgrade, troubleshoot or remove the tools](install.md#upgrade)
- [Recover an interrupted sync](handoffs.md#sync-across-devices)
- [Automate the CLI and interpret exit codes](handoffs.md#non-interactive-commands)
- [Understand data exposure](../SECURITY.md) and [respond to a leak](leak-response.md)
- [Read the storage contract](../SPEC.md) and [run the tests](../CONTRIBUTING.md)
