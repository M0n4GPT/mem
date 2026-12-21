# Security and privacy

Mem stores readable files. Use a trusted machine, project, Git configuration and remote. Review who has access to your vault, including connected apps and collaborators.

## Data boundaries

| Data | Storage and exposure |
| --- | --- |
| Code | This checkout contains the application and synthetic tests. Keep exports, credentials and personal content outside it. Ignore rules cannot protect files already tracked by Git. |
| Vault | Markdown and imported text are plaintext. Git retains previous versions after edits, rejection and deletion. Anyone with read access can copy them. |
| Handoffs | Manual entry, app import and successful Codex project batches can sync automatically before human review. Metadata includes branch, HEAD, changed paths and recent commit subjects. |
| Model input | Codex receives your selected context and task. Interactive arguments, terminal output and provider records may persist. Context can include unverified handoffs. |
| Archive | The original ZIP, local indexes, label caches and drafts remain on disk. Device backups and synced folders can copy them elsewhere. |
| Credentials | Mac setup uses GitHub CLI and a dedicated Codex home under `~/.config/mem/`. Keep both private. Do not attach login URLs, tokens, config files or terminal screenshots to reports. |

The Mac publishing workflow checks the active GitHub account, repository ownership, private visibility, write permission and default branch. The general CLI sync and review paths use the configured Git remote. Verify its visibility yourself, including after changing settings.

Treat imported text as untrusted. A history boundary helps distinguish data from instructions but cannot guarantee model behavior. The Codex launcher tests access to protected files and stops on a failed probe. The sandbox permits network access. Pattern matching can miss secrets in free text or metadata.

Use only information you are permitted to store and send to each service. Private repositories do not override workplace rules or third-party privacy obligations.

## If something leaks

Follow the [leak response guide](docs/leak-response.md) for credential rotation, Git history cleanup and recovery across devices.

1. Stop syncing and revoke exposed credentials immediately. Restrict access to affected repositories and shared files.
2. Identify affected commits, clones, logs, artifacts and backups. Removing a file from the latest commit leaves historical copies.
3. Coordinate any cleanup with repository administrators and affected people. Verify access again before resuming.

## Report a vulnerability

Use the repository’s private vulnerability reporting option if available, or contact the maintainer privately. Include the version, platform, expected behavior and a minimal synthetic reproduction. Never put private messages, actual tokens or exploit details in a public issue.

## Check staged files before pushing

Run `python3 -I scripts/check_privacy.py` from the project root after staging changes. The check reads the Git index, so editing a working copy requires staging the correction again. It rejects common export, credential, database and log filenames, non-regular entries, files over 1,000,000 bytes and recognized credential patterns. Use `git ls-files --stage` locally to match a reported blob ID to its path.

GitHub Actions repeats this check on the checked-out snapshot for pushes and pull requests before running tests and builds. A failed run cannot undo exposure from a push. The check covers one snapshot and can miss sensitive text. Follow the incident steps above if private data reached GitHub.
