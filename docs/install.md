# Install, upgrade and recover Mem

[Home](../README.md) · [Guides](README.md) · [All releases](https://github.com/M0n4GPT/mem/releases)

## Choose one installation

Mem works on macOS and Linux. A user account has one vault setting in `~/.config/mem/config.toml`. You can link many projects to that vault.

| Goal | Installation |
| --- | --- |
| Use handoffs with a local vault or a Git remote of your choice | Follow the CLI instructions below. No AI account is required. |
| Use the Mac launchers for an exported ChatGPT ZIP | Follow [Mac Setup](history.md#first-installation) first. It creates its own environment and requires a private GitHub vault. Skip `mem init`. |
| Search a dialogue snapshot already stored in a vault | Use either installation with that vault. See [search prerequisites](search.md). |

The CLI can run without Codex. Direct Codex sessions need a supported standalone CLI and working process isolation. The [project guide](handoffs.md#use-codex) explains the extra requirements. Windows has no native launcher.

## Get a release

Use the [v0.8.0 release page](https://github.com/M0n4GPT/mem/releases/tag/v0.8.0). Download files into a new directory outside any vault.

| File | Contents |
| --- | --- |
| [mem-0.8.0.zip](https://github.com/M0n4GPT/mem/releases/download/v0.8.0/mem-0.8.0.zip) | Recommended. Full Git snapshot with [agent skills](skills.md), launchers, documentation, tests, lockfile and source. |
| `mem-0.8.0-py3-none-any.whl` | Python CLI for an existing Python 3.11+ environment. Install the exact downloaded file with `python -m pip install ./mem-0.8.0-py3-none-any.whl` in a fresh virtual environment. |
| `mem-0.8.0.tar.gz` | Python source distribution for builders. Use the full ZIP for Mac scripts or contributions. |
| [SHA256SUMS](https://github.com/M0n4GPT/mem/releases/download/v0.8.0/SHA256SUMS) | Digests for the three named assets. GitHub also generates its own source archives with different hashes. |

Before extracting, run one command in your download directory. Compare the entire digest with the line for the matching file in `SHA256SUMS`. Stop if it differs. A matching checksum detects a changed download. It does not authenticate the publisher.

```sh
shasum -a 256 mem-0.8.0.zip     # macOS
sha256sum mem-0.8.0.zip        # Linux
```

The Mac launchers are unsigned shell scripts. Review them before use and follow your device's security policy. The project uses third-party tools under their own licenses. It does not bundle Git, uv, GitHub CLI or Codex.

## Install the CLI

Use Git, Python 3.11+ and [uv](https://docs.astral.sh/uv/getting-started/installation/). From the extracted folder containing `pyproject.toml`, run the following in Bash or Zsh.

```sh
uv sync --locked --no-dev
source .venv/bin/activate
mem --help
```

Open a fresh terminal? Activate the same environment again from that folder. Keep the source folder in place. Run the [temporary demo](../README.md#quick-start) to try a handoff before selecting a vault.

## Connect a project

For a **new local vault**, run `mem init` once. Replace the example project path with your existing Git checkout and choose a short, stable project ID. Use separate directories for source code, the vault and your project.

```sh
mem init "$HOME/mem-vault"
cd "$HOME/projects/example"
mem link example
mem handoff --manual
mem inbox
mem context
```

For a **new remote vault**, follow [sync across devices](handoffs.md#sync-across-devices) before saving notes. For an **existing remote vault**, clone it into a separate directory and point `mem init` at the clone. Never initialize a second unrelated history for the same remote.

A project link is local to each checkout. Run `mem link` once in each project. In a later session, activate the CLI and return to that project before running `mem context`. Use `mem sync` first if another device has made changes.

## Upgrade

1. Back up the vault, settings and any local archives privately. Check for unsynced changes. Keep the previous installation until the new one works.
2. Extract the new release in a separate folder. **CLI users** should open a fresh terminal and repeat [Install the CLI](#install-the-cli). **Mac Setup users** should [update the dedicated environment](history.md#upgrading-from-the-earlier-mac-setup).
3. In a linked project, run `mem inbox` and `mem context --stats > /dev/null`. For Codex, also run `mem doctor`. No reimport is required for an existing verified v0.7.0 dialogue snapshot.

## Troubleshooting and removal

| Symptom | What to do |
| --- | --- |
| `mem` is missing or shows unfamiliar commands | Run `command -v mem` and activate the intended environment. For Mac Setup use `$HOME/MemPersonal/bin/mem`. |
| Another vault is configured | Inspect the existing local configuration privately. Keep its vault path until you have verified the backup and chosen the intended installation. |
| No search results or missing snapshot | Check [which index you created](README.md#find-old-conversations). Archive alone supports Browse. |
| Doctor reports missing Codex | Manual handoffs and local search work independently. See [Codex setup](handoffs.md#use-codex) for direct sessions. |
| Sync stopped or review did not push | Check the [recovery table](handoffs.md#sync-across-devices) before retrying. |

To stop using the CLI, close sessions and deactivate its virtual environment. You can remove a dedicated tool checkout after checking it contains no personal files. **Keep `~/MemPersonal` intact** until you have separately secured the vault, pilot and any pending work. Removing an installation does not revoke service credentials or erase Git history, provider records or backups. See [data boundaries](../SECURITY.md#data-boundaries).
