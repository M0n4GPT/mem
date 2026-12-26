# Mem

**Continue a project in another AI chat without retelling the whole story.**

Mem is a command-line tool that saves project notes as Markdown in a separate Git repository called a **vault**. Write down what changed, what remains open and why you made a decision. Preview the next session’s context before sharing it. You can also search a ChatGPT export for the original conversation.

[![CI](https://github.com/M0n4GPT/mem/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/M0n4GPT/mem/actions/workflows/ci.yml)
[Latest release](https://github.com/M0n4GPT/mem/releases/latest) · [Guides](docs/README.md) · [Changelog](CHANGELOG.md) · [Privacy](SECURITY.md) · [MIT license](LICENSE)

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

> [!IMPORTANT]
> Keep this public code repository separate from your private vault. Vault files are readable text. With a remote configured, new handoffs can sync **before review**. Git retains earlier versions. [Check what leaves your device](SECURITY.md) before using real data.

## Quick start

Use Git, Python 3.11+ and [uv](https://docs.astral.sh/uv/getting-started/installation/). The first installation may download dependencies. Start from a fresh terminal in a folder where you keep tools.

```sh
git clone --branch v0.8.0 --depth 1 https://github.com/M0n4GPT/mem.git mem-0.8.0
cd mem-0.8.0
uv sync --locked --no-dev
source .venv/bin/activate
```

Already downloaded the [release ZIP](https://github.com/M0n4GPT/mem/releases/download/v0.8.0/mem-0.8.0.zip)? Extract it, open the folder in Terminal and run the last two commands.

**Try one handoff.** Paste the entire block into Bash or Zsh. It uses a temporary home, a sample project and a local vault. It leaves your existing Mem settings alone and makes no model calls or pushes.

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
  printf '%s\n' 'Parsed the sample.' 'Check leap years.' 'Use UTC to avoid timezone drift.' 'Test February 29.' | mem handoff --manual
  mem inbox
  mem context --stats
)
```

Look for `Saved locally. No origin configured` and `Test February 29.` in the preview. The report shows how much of the context budget remains. The temporary files stay under the folder printed by `mem init`. Your shell returns to the tool directory.

For ongoing use, [connect a real project](docs/install.md#connect-a-project) or [follow Mac Setup](docs/history.md). Choose one setup per user account.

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
