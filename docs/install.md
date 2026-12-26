# Install, upgrade and recover Mem

[Home](../README.md) · [Guides](README.md) · [All releases](https://github.com/M0n4GPT/mem/releases)

## Choose one installation

Mem works on macOS and Linux. A user account has one vault setting in `~/.config/mem/config.toml`. You can link many projects to that vault.

| Goal | Installation |
| --- | --- |
| Use handoffs with a local vault or a Git remote of your choice | [Install the CLI](#install-the-cli) with pipx or uv. No AI account is required. |
| Use the Mac launchers for an exported ChatGPT ZIP | Follow [Mac Setup](history.md#first-installation) first. It creates its own environment and requires a private GitHub vault. Skip `mem init`. |
| Search a dialogue snapshot already stored in a vault | Use either installation with that vault. See [search prerequisites](search.md). |

The CLI can run without Codex. Direct Codex sessions need a supported standalone CLI and working process isolation. The [project guide](handoffs.md#use-codex) explains the extra requirements. Windows has no native launcher.

## Get a release

Use the [v0.8.0 release page](https://github.com/M0n4GPT/mem/releases/tag/v0.8.0). Download files into a new directory outside any vault.

| File | Contents |
| --- | --- |
| [mem-0.8.0.zip](https://github.com/M0n4GPT/mem/releases/download/v0.8.0/mem-0.8.0.zip) | Full Git snapshot with [agent skills](skills.md), launchers, documentation, tests, lockfile and source. |
| [mem-0.8.0-py3-none-any.whl](https://github.com/M0n4GPT/mem/releases/download/v0.8.0/mem-0.8.0-py3-none-any.whl) | Python CLI for [pipx](#cli-only-with-pipx) or a fresh Python 3.11+ virtual environment. In a virtual environment, run `python -m pip install ./mem-0.8.0-py3-none-any.whl`. |
| `mem-0.8.0.tar.gz` | Python source distribution for builders. Use the full ZIP for Mac scripts or contributions. |
| [SHA256SUMS](https://github.com/M0n4GPT/mem/releases/download/v0.8.0/SHA256SUMS) | Digests for the three named assets. GitHub also generates its own source archives with different hashes. |

Before extracting or installing a downloaded file, run one command in your download directory with the filename you downloaded. Compare the entire digest with the line for the matching file in `SHA256SUMS`. Stop if it differs. A matching checksum detects a changed download. It does not authenticate the publisher.

```sh
shasum -a 256 mem-0.8.0.zip     # macOS
sha256sum mem-0.8.0.zip        # Linux
```

The Mac launchers are unsigned shell scripts. Review them before use and follow your device's security policy. The project uses third-party tools under their own licenses. It does not bundle Git, uv, GitHub CLI or Codex.

## Install the CLI

Both methods require Git and Python 3.11+. Choose one, then run the [temporary demo](../README.md#quick-start) before selecting a vault.

### CLI only with pipx

With [pipx](https://pipx.pypa.io/stable/installation/) on your PATH, install the wheel directly from the release. Use the full URL because the name `mem` on PyPI belongs to another project.

```sh
pipx install https://github.com/M0n4GPT/mem/releases/download/v0.8.0/mem-0.8.0-py3-none-any.whl
mem --help
```

To check the digest first, [download and verify the wheel](#get-a-release) using its filename in place of the ZIP, then run `pipx install ./mem-0.8.0-py3-none-any.whl` instead. If the command is missing after installation, run `pipx ensurepath` and reopen the terminal.

pipx creates an isolated environment and resolves dependencies at install time. It does not install [agent skills](skills.md) or [Mac launchers](history.md#first-installation).

### Full checkout with uv

For locked dependencies, install [uv](https://docs.astral.sh/uv/getting-started/installation/) and clone the release tag outside your vault. If you already extracted the [full ZIP](#get-a-release), open that folder and skip the first two lines.

```sh
git clone --branch v0.8.0 --depth 1 https://github.com/M0n4GPT/mem.git mem-0.8.0
cd mem-0.8.0
uv sync --locked --no-dev
source .venv/bin/activate
mem --help
```

Keep the source folder in place. In a new terminal, activate the same environment again from that folder.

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

A project link is local to each checkout. Run `mem link` once in each project. In a later session, activate the environment if using uv and return to that project before running `mem context`. Use `mem sync` first if another device has made changes.

## Upgrade

1. Back up the vault, settings and any local archives privately. Check for unsynced changes. Keep the previous installation until the new one works.
2. **pipx** installs a specific release. Use `pipx install --force` with the full URL of the new wheel. **uv** users should repeat the [checkout instructions](#full-checkout-with-uv) in a new folder. **Mac Setup users** should [update the dedicated environment](history.md#upgrading-from-the-earlier-mac-setup).
3. In a linked project, run `mem inbox` and `mem context --stats > /dev/null`. For Codex, also run `mem doctor`. No reimport is required for an existing verified v0.7.0 dialogue snapshot.

## Troubleshooting and removal

| Symptom | What to do |
| --- | --- |
| `mem` is missing or shows unfamiliar commands | Run `command -v mem` and activate the intended environment. For Mac Setup use `$HOME/MemPersonal/bin/mem`. |
| Another vault is configured | Inspect the existing local configuration privately. Keep its vault path until you have verified the backup and chosen the intended installation. |
| No search results or missing snapshot | Check [which index you created](README.md#find-old-conversations). Archive alone supports Browse. |
| Doctor reports missing Codex | Manual handoffs and local search work independently. See [Codex setup](handoffs.md#use-codex) for direct sessions. |
| Sync stopped or review did not push | Check the [recovery table](handoffs.md#sync-across-devices) before retrying. |

To stop using the CLI, close sessions. For pipx, use `pipx list` to confirm the installation and `pipx uninstall mem` to remove it. For uv, deactivate the virtual environment. You can remove a dedicated tool checkout after checking it contains no personal files. **Keep `~/MemPersonal` intact** until you have separately secured the vault, pilot and any pending work. Removing an installation does not revoke service credentials or erase Git history, provider records or backups. See [data boundaries](../SECURITY.md#data-boundaries).
