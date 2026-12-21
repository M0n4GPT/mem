# Mem

**Pick up a project where you left off, even in a different chat app.**

Mem saves a short Markdown handoff in a separate Git repository called a *vault*. You can preview what the next session will see, approve a lasting decision, or search an old ChatGPT export on your Mac.

[Quick start](#quick-start) · [Share a handoff](docs/handoffs.md) · [Search ChatGPT history](docs/history.md) · [Privacy](SECURITY.md) · [Leak response](docs/leak-response.md) · [Changelog](CHANGELOG.md)

| I want to… | Start here | What leaves my device? |
| --- | --- | --- |
| Save progress in a local project | `mem handoff --manual` | Nothing with a local-only vault. A configured remote receives the handoff automatically. |
| Check how much history fits | [`mem context --stats`](docs/handoffs.md#check-the-context-budget) | Nothing. The preview and estimates stay local. |
| Resume in Codex | `mem context`, then `mem run codex --batch -` | Codex receives selected context and your task. A valid handoff goes to the inbox. |
| Switch to another chat app | `mem export` and `mem import` | You choose which Markdown file to share. Import tries to sync the reply. |
| Search imported messages from the terminal | [`mem search`](docs/search.md) | Local results with source IDs. |
| Look up a conversation | [Mac history guide](docs/history.md) | Archive and Browse run locally. Publishing a searchable copy requires a separate confirmation. |

> **Keep code and data separate.** This repository contains the application. Your vault holds private information in plaintext. Never use this source checkout as a vault or publish your vault.

## Quick start

Use macOS or Linux with Git, Python 3.11+ and [uv](https://docs.astral.sh/uv/). The local example needs no model, account or remote. If you want the Mac archive workflow, [start with Mac setup](docs/history.md) instead. Both paths use one configuration per user.

From the root of a trusted checkout, install the locked dependencies and activate the CLI for this terminal.

```sh
uv sync --locked --no-dev
source .venv/bin/activate
mem --help
```

Create a local vault and a small example project in separate directories. Use fresh paths, or run `mem link` inside an existing trusted Git project.

```sh
mem init "$HOME/mem-vault"
git init -b main "$HOME/mem-demo"
cd "$HOME/mem-demo"
mem link demo
mem handoff --manual
```

Answer the four prompts. For example, a handoff about a small data import could read like this.

| Prompt | Example |
| --- | --- |
| Completed | Parsed the first sample file. |
| Pending | Check dates near midnight. |
| Decisions (with reasons) | Store dates in UTC so reports agree across time zones. |
| Next step | Add a test for the last day of the month. |

Run `mem inbox` to see the new entry. Run `mem context` to preview the next session. A local-only vault reports `Saved locally. No origin configured`. That is a successful save.

## What becomes a memory?

- **Working notes** can appear in the next session immediately. Mem includes up to two recent unverified handoffs for the linked project. They expire within seven days.
- **Approved notes** stay in `projects/<id>.md` or the shared `profile.md`. Only promote material you want to reuse. Rejection archives the original.
- **Chat history** is a separate search collection. Searching never updates a preference or sends the whole collection to a model.

Mem does not copy hidden model state or continuously record chat sessions. Direct execution supports Codex CLI. ChatGPT, Gemini, Claude and other file-capable clients can use manual Markdown exchange. Their file handling and model behavior vary.

## Where to go next

- [Project workflows](docs/handoffs.md) covers review, remote sync, offline recovery and Codex sign-in.
- [Mac history](docs/history.md) covers setup, local browsing, optional publishing and upgrade instructions.
- [Security and privacy](SECURITY.md) explains what can be exposed and how to report a problem.
- [Design and validation](SPEC.md) describes the storage contract, test suite and planned editing workflow.

## License

Mem is available under the [MIT License](LICENSE).
