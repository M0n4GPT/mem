# Changelog

[Home](README.md) · [Search guide](docs/search.md) · [Security](SECURITY.md)

[Release archive](https://github.com/M0n4GPT/mem/releases) · [Install or upgrade](docs/install.md)

## Unreleased

The quick start shows a handoff across two sessions and installs the CLI with pipx from the GitHub release wheel. The [installation guide](docs/install.md#install-the-cli) also covers the locked uv setup.

## 0.8.0 — Manual Agent Skills

[Download v0.8.0](https://github.com/M0n4GPT/mem/releases/tag/v0.8.0) · [Browse tagged source](https://github.com/M0n4GPT/mem/tree/v0.8.0)

Two optional [manual skills](docs/skills.md) load linked project context or preview a handoff before saving. [AGENTS.md](AGENTS.md) guides repository development. CI checks documented CLI examples against the command definitions.

The [client compatibility guide](docs/skills.md#testing-with-antigravity-cli) records a local save and recall test with Antigravity CLI 1.6.4 on macOS. Remote sync was outside the test.

The documentation now includes an isolated handoff demo, a download and upgrade guide, and a contributor checklist. CLI behavior and the vault format are unchanged.

## 0.7.0

[Download v0.7.0](https://github.com/M0n4GPT/mem/releases/tag/v0.7.0) · [Browse tagged source](https://github.com/M0n4GPT/mem/tree/v0.7.0)

### Check privacy before syncing

`mem doctor` now warns when imported conversations may be present or a vault remote points to GitHub. These local checks run even when uncommitted changes block sync. The notices leave the exit status unchanged.

```mermaid
flowchart TD
    A[Read local vault metadata] --> B{Imports directory or link?}
    B -->|Yes| C[Flag possible conversation history]
    B -->|No| D[Check fetch and push addresses]
    C --> D
    D --> E{Recognized GitHub host?}
    E -->|Yes| F[Ask the owner to verify access]
    E -->|No| G[Continue diagnostics]
    F --> G
```

The [leak response guide](docs/leak-response.md) covers immediate containment, credential rotation, Git history cleanup and safe recovery across devices.

### See what fits before starting a session

Run `mem context --stats > /dev/null` to see how much room remains for handoffs. The report identifies each section that was shortened or left out. You can also see how a promotion would change the cost of loading approved notes before you confirm.

```mermaid
flowchart TD
    A[Load the profile and project notes] --> B[Add eligible preferences and recent handoffs]
    B --> C[Count rendered characters and reserve space for boundaries]
    C --> D{Does everything fit?}
    D -->|Yes| E[Keep all selected sections]
    D -->|No| F[Trim the end and add a notice]
    E --> G[Send the preview to stdout]
    F --> G
    G --> H[Report loaded and full sizes on stderr]
```

See [how to read the report and set file size warnings](docs/handoffs.md#check-the-context-budget).

### Search imported conversations

Use `mem search "travel budget"` to find a past discussion and `mem history show ID` to read the original message. Filter by speaker or date to distinguish your own words from suggestions an assistant made. Long results include a continuation offset.

```mermaid
flowchart TD
    A[Enter keywords] --> B[Verify the local snapshot]
    B -->|Invalid or incomplete| C[Stop before displaying results]
    B -->|Valid| D[Match all terms in one message]
    D --> E[Filter by speaker and date]
    E --> F[Show recent matches with source IDs]
    F --> G{Need more detail?}
    G -->|Yes| H[Open a message by ID]
    H --> I[Follow linked replies within the conversation]
    G -->|No| J[Finish locally]
```

Search reads the local vault. You decide which excerpts to share with another app. See the [command examples and output limits](docs/search.md).

### Use Mem in scripts

Automated callers can supply `--author` to ingest a handoff without waiting for a prompt. A missing author in a pipeline now returns exit code 2. Error messages stay readable when CI forces terminal colors. Vault lock waits are limited to five seconds.

```mermaid
flowchart LR
    A[Receive handoff] --> B{Valid input?}
    B -->|No| C[Report error on stderr]
    B -->|Yes| D[Save to local inbox]
    D --> E{Remote configured?}
    E -->|No| F[Report local save]
    E -->|Yes| G[Try to sync]
    G -->|Success| H[Report synced]
    G -->|Offline| I[Keep local copy for retry]
```

See [exit codes and recovery](docs/handoffs.md#non-interactive-commands).

### Check changes on GitHub

Pushes and pull requests run a privacy check before tests and packaging. Run `python3 -I scripts/check_privacy.py` **before pushing** to catch private files while they are still local.

```mermaid
flowchart TD
    A[Push or pull request] --> B[Inspect tracked files]
    B -->|Blocked file or possible credential| C[Fail the check and skip the build]
    B -->|Pass| D[Install locked dependencies]
    D --> E[Run tests and list skipped cases]
    E -->|Pass| F[Build wheel and source archive]
    E -->|Fail| G[Report failing tests]
```

The first CI run caught a formatting issue in piped error messages. After the fix, both the [push](https://github.com/M0n4GPT/mem/actions/runs/50584292546) and [pull request](https://github.com/M0n4GPT/mem/actions/runs/50584316018) checks passed. A [synthetic export](https://github.com/M0n4GPT/mem/actions/runs/50584013774) triggered the expected rejection.

## 0.6.0

Added English setup and usage guides, account-aware private vault checks and support for earlier local archives. Published under the [MIT License](LICENSE).
