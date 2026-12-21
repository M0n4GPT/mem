# Respond to a memory leak

[Home](../README.md) · [Security and privacy](../SECURITY.md) · [Handoff guide](handoffs.md)

**If you suspect exposure, pause syncing on every device and revoke exposed credentials immediately.** A private repository can still have readers, connected apps and independent copies. Deleting a file in a new commit leaves earlier versions readable.

## Understand a doctor warning

Run `mem doctor` from a linked project. The privacy checks use local directory metadata and Git settings. They make no requests to GitHub, read no conversation text and write notices to stderr. A warning alone does not change the exit code.

| Notice | What to check |
| --- | --- |
| `imports/` may contain original conversations | Review the directory locally before sharing or syncing. Even an empty directory or a symbolic link triggers this precaution. |
| GitHub remote detected | Open each destination on GitHub. Check visibility, collaborators, teams, deploy keys and installed apps. Check fetch and push destinations separately. |

Mem recognizes standard GitHub.com URLs, including SSH. A custom SSH alias, an enterprise host or a past remote may escape detection. A clean check cannot establish who has seen the data. Check old commits even if `imports/` is gone.

## 1. Contain the exposure

- Stop Mem sessions, scheduled jobs and pushes on all devices. Manual handoffs, imports and batch runs can sync before review. Ask collaborators to pause. Restrict repository and shared file access immediately.
- From a trusted device, revoke exposed tokens, keys and sessions at the issuer. Secure any compromised account that can issue more credentials first. Generate replacements with minimal permissions, update trusted clients and confirm the old credentials no longer work. Review access logs for unexpected activity.
- Record the affected repository, time range, commit IDs, paths and possible recipients in a restricted incident record. Keep raw secrets and conversations out of tickets, screenshots and public issues. Follow applicable reporting and evidence retention requirements. If work or other people's data is involved, contact the responsible security or privacy team promptly.

## 2. Trace the copies

Determine whether the data was only staged, committed locally, pushed, or shared outside Git. If you cannot establish the boundary, assume it may have left the device.

| Location | Action |
| --- | --- |
| Local files and Git | Check staged changes, branches, tags, renamed paths, worktrees, stashes, reflogs, other clones and mirrors. Include inbox, archive, approved notes and Git facts. |
| GitHub | Check forks, pull requests, cached diffs, commit links, Actions logs, artifacts, caches and release downloads. Ask fork owners to coordinate cleanup. |
| Other services | Check uploaded handoffs, shared links, model sessions and provider retention settings. Request deletion where available. |
| Devices and backups | Check export ZIPs, local indexes, generated previews, cloud folders, snapshots and backups. Quarantine affected backups and prevent automatic restoration. Follow retention policy for deletion or expiry. |

## 3. Remove the affected history

**Only staged?** Unstage the affected paths, move private files out of the checkout and review the staged diff locally. Add ignore rules for files that must stay local. If content was ever committed, continue below.

**Committed?** Coordinate with the repository owner before rewriting history. Preserve required evidence and unrelated work securely. If the commits never left one machine, keep recovery local. Never publish a contaminated copy to make cleanup easier.

For a shared repository, have an authorized maintainer freeze writes and work in a fresh, isolated mirror containing all affected refs. Identify every historical path and review the [GitHub sensitive data removal guide](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository) before proceeding.

The following example illustrates removing a **fictional file** from history with `git-filter-repo` 2.47 or later. It rewrites commits. Use only in an approved disposable cleanup copy after replacing the example path. Never run it in your working vault.

```sh
git filter-repo --sensitive-data-removal --invert-paths --path example/private-note.md
```

- Include a separate `--path` for every old name. A path filter leaves copies embedded in other files intact. If you must retain the files, review the tool's `--replace-text` option for text redaction. Protect any replacement file outside the repository. Avoid putting secret values in shell history.
- Inspect the rewritten branches and tags locally. Check the affected paths and scan reachable history for copied text and credentials using trusted local tools. Review the tool's changed refs and first changed commits. Commit IDs change and signatures can be lost.
- For a previously published leak, verify the exact destination again. The tool may remove `origin`. Have an administrator coordinate replacement of affected remote branches and tags, handle protected refs and restore protections immediately. A routine `mem sync` cannot replace published history. Avoid blind mirror pushes that could overwrite unrelated changes.
- Ask GitHub Support about sensitive cached views, pull request references and server-side garbage collection when eligible. Provide repository details and affected commit IDs privately. Independently hosted forks and downloaded copies require separate action. Cleanup cannot guarantee erasure from third-party systems.

## 4. Verify before resuming

1. Inspect a fresh clone from the cleaned destination. Check all affected branches, tags and old paths. Verify repository visibility and access manually.
2. Have every collaborator replace affected clones and worktrees. Review any unsynced work separately before reapplying it. Merging an old branch can restore the leak.
3. Rebuild affected local indexes and previews from clean inputs. Ensure backup restores and scheduled imports cannot reintroduce removed content.
4. Confirm credential rotation, service cleanup and outstanding retention risks. Run `mem doctor` and review a local `mem context` preview in private. Resume one device first, then verify its changes before restarting other devices.
