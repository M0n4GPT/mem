# Mem

**Pick up a project in a new AI chat without explaining it all over again.**

Mem is a local-first CLI that saves decisions and next steps as Markdown in a separate Git repository (your **vault**). Run `mem context` to preview what to share in your next coding session.

![Terminal excerpts from two sessions. Save a handoff with mem handoff --manual, then run mem context to recall why the project uses UTC and what to test next.](docs/handoff.png)

[![CI](https://github.com/M0n4GPT/mem/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/M0n4GPT/mem/actions/workflows/ci.yml)
[Quick start](#quick-start) · [Latest release](https://github.com/M0n4GPT/mem/releases/latest) · [Guides](docs/README.md) · [Changelog](CHANGELOG.md) · [Privacy](SECURITY.md) · [MIT license](LICENSE)

## Quick start

On macOS or Linux with Git, Python 3.11+ and [pipx](https://pipx.pypa.io/stable/installation/), install the CLI from the GitHub release.

```sh
pipx install https://github.com/M0n4GPT/mem/releases/download/v0.8.0/mem-0.8.0-py3-none-any.whl
```

Use the full URL. The `mem` package on PyPI is a different project. See [other installation options](docs/install.md#install-the-cli) for uv, the full ZIP and Mac launchers.

**Try one handoff.** Paste this block into Bash or Zsh. It uses a temporary home, sample project and local vault. It leaves your settings alone, calls no model and pushes nothing.

```sh
(
  set -e
  demo=$(mktemp -d)
  export HOME="$demo"
  cd "$demo"
  mem init "$HOME/vault"
  git init -q -b main project
  cd project
  mem link demo
  printf '%s\n' 'Parsed invoice dates.' 'Check leap years.' \
    'Use UTC to avoid date shifts.' 'Test February 29.' | mem handoff --manual
  mem inbox
  mem context --stats
)
```

Look for `Saved locally. No origin configured`, then `Test February 29.` under **Next step**. The shell returns to your starting directory. The demo project and vault stay in a temporary folder. `mem init` prints the vault path.

> [!IMPORTANT]
> Keep this public code repository separate from your private vault. Vault files are readable text. With a remote configured, new handoffs can sync **before review**. Git retains earlier versions. [Check what leaves your device](SECURITY.md) before using real data.

## Choose a starting point

| I want to… | Start here |
| --- | --- |
| Try a handoff without an AI account | [Run the local demo](#quick-start) on macOS or Linux |
| Save decisions for a real project | [Set up a vault](docs/install.md#connect-a-project) and [review notes](docs/handoffs.md#save-and-review) |
| Continue in another chat app | [Export and import Markdown](docs/handoffs.md#move-between-apps) |
| Use explicit agent skills | [Load or save a handoff](docs/skills.md) in Claude Code or Codex. See the [Antigravity CLI test](docs/skills.md#testing-with-antigravity-cli). |
| Start a Codex CLI session | [Configure the sandbox](docs/handoffs.md#use-codex) |
| Browse a ChatGPT export on a Mac | [Use Mac Setup and Archive](docs/history.md) |
| Find a message in an existing vault import | [Search by keyword, speaker or date](docs/search.md) |
| Upgrade an installation | [Choose your installation type](docs/install.md#upgrade) |

## How memory works

```mermaid
flowchart TD
    A[Save a handoff] --> B[Project inbox]
    B -->|Recent and unexpired| C[Preview context]
    B -->|You approve| D[Project notes or shared profile]
    D --> C
    B -->|You reject| E[Archive]
    C --> F[Start Codex or share Markdown]
    G[Imported chat history] --> H[Search original messages]
    H -->|You select an excerpt| A
```

- **Working notes** carry the next step. Up to two recent unverified handoffs for the linked project can appear automatically. They expire within seven days.
- **Approved notes** preserve decisions across sessions. `mem promote` appends the handoff to one project or your shared profile. The original moves to the archive.
- **Chat history** is searchable separately. A search never promotes a message. The dialogue archive stays out of automatic context. The personal project can also include a separately published preference snapshot.

Mem launches Codex CLI directly. ChatGPT, Claude, Gemini and other apps that can exchange files use a manual Markdown handoff. Mem cannot transfer hidden model state, verify who wrote a reply or continuously capture conversations.

## Project resources

[Installation and downloads](docs/install.md) · [All guides](docs/README.md) · [Design](SPEC.md) · [Contributing](CONTRIBUTING.md) · [Report a security issue](SECURITY.md#report-a-vulnerability) · [Respond to a leak](docs/leak-response.md)

Mem is distributed under the [MIT License](LICENSE).
