# Project handoffs

[Home](../README.md) · [Mac history](history.md) · [Privacy](../SECURITY.md)

Run project commands inside a linked Git checkout. Use the same project ID on every device. A link creates `.mem.toml` and `.mem/outbox/` locally and updates Git’s local exclude file. The project and vault must be separate directories.

## Save and review

1. Run `mem handoff --manual`. Include decisions, reasons, open work and the next step. Leave out credentials and private identifiers.
2. Run `mem inbox` and copy the record ID. Run `mem show ID` to inspect the full text and Git facts. Replace `ID` with the actual value.
3. Choose one action below. Replace `demo` with the linked project ID. If you have no remote, append `--local` to the command. Check the preview, especially the destination and branch. Press Enter to cancel or confirm once to commit and push when a remote is configured.

| Action | Command |
| --- | --- |
| Keep for the demo project | `mem promote ID --to projects/demo.md` |
| Share across all projects | `mem promote ID --to profile.md` |
| Remove from active use and archive | `mem reject ID` |
| Commit the review only on this machine | Add `--local` to promote or reject |

Promotion appends the entire handoff body with a source link. Git facts stay in the archive. If only one decision should last, write a shorter handoff before approving it. A later promotion does not remove an older statement.

## Move between apps

Create a new file outside both the project and vault. Review its contents before attaching it to a chat.

```sh
mem export --output "$HOME/demo-context.md"
```

Ask the receiving app to use the attachment for background. Give it a task. At the end, ask it to generate a handoff using the exact template in the attachment. A valid reply for project `demo` looks like this.

```markdown
# mem-handoff demo
## Completed
Checked the month-end sample.
## Pending
Test the leap-year case.
## Decisions (with reasons)
Use UTC to keep reports consistent.
## Next step
Add a February 29 fixture.
# end mem-handoff
```

Save the raw reply as UTF-8 Markdown without surrounding code fences. Check it for sensitive details, then run the following commands.

```sh
mem import "$HOME/demo-reply.md" --author chatgpt
mem inbox
mem context
```

The author is a label you supply. Mem cannot authenticate the sender. Import adds local Git facts and tries to sync immediately. If an interruption left a handoff in the outbox, inspect it and run `mem ingest --author chatgpt` with the correct source. Invalid records can be moved to `.mem/rejected/`.

## Check the context budget

Run this from a linked project to see the estimates without printing your history.

```sh
mem context --stats > /dev/null
```

To read the preview alongside its estimates, run `mem context --stats --budget 2000`. History goes to stdout. The report and warnings go to stderr. The report includes file names and handoff IDs, so check it before sharing logs.

- **Loaded / full** compares what fits with the size of each selected section before trimming. A partial section loses its ending. An omitted section contributes no text. The full column covers the selected history only. Expired entries and older handoffs outside the two most recent eligible entries are excluded.
- **Formatting** covers the safety notice, boundaries, separators and any truncation notice. A truncation notice can make this row larger in the loaded column.
- **Total** uses the rendered character count divided by four, rounded up. Individual rows round separately. Actual token counts vary by model and language, especially for Chinese text. Your task and the agent's own instructions use additional space.
- **Budget** defaults to 4,000 estimated tokens. The report warns at 80% usage and flags truncation. If the next step is missing, try a larger budget or shorten approved notes. Use the same `--budget` when you run Codex.

Before you confirm `mem promote`, compare the estimates for the profile and the source project's approved notes, including formatting. These figures show the full recurring cost against the default budget. They exclude imported preferences and temporary handoffs, which can change between sessions. Promoting to the profile also affects other projects.

Both `mem context` and the promotion preview warn when a selected profile or project file exceeds 12,000 characters. To change this warning, add the following table to `~/.config/mem/config.toml` after the top-level `vault` setting. If the table exists, edit it in place.

```toml
[context]
warn_chars = 8000
```

Use a positive integer. The warning counts file characters before rendering and leaves the budget unchanged.

## Review privacy notices

`mem doctor` warns when the vault has an `imports/` directory or a recognized GitHub destination. It checks local settings only. Verify access on GitHub before syncing. See [what each warning means](leak-response.md#understand-a-doctor-warning).

## Use Codex

Use a trusted standalone CLI. On macOS, the isolation check requires `sandbox-exec`. Linux uses `/usr/bin/bwrap` and must allow unprivileged namespaces. Run `mem doctor` first. If necessary, add a single `[codex]` table to `~/.config/mem/config.toml` with `executable` set to the absolute path of your CLI.

For the Mac setup, activate the tools with `export PATH="$HOME/MemPersonal/bin:$PATH"` and run commands from `~/MemPersonal/pilot`. The dedicated Codex home must be private. Sign in through the official page on a device you control.

```sh
mem doctor
CODEX_HOME="$HOME/.config/mem/codex-home" codex login
mem doctor --login
mem context --budget 2000
printf '%s\n' 'Review the pending test plan and prepare a handoff.' | mem run codex --batch -
```

The batch runs in a temporary, isolated workspace. It cannot edit your project. The host validates the final reply and saves a correctly formatted project handoff. `NO_HANDOFF` means there was nothing to save. Use `--clean` for no history or `--profile` for shared context only. Neither mode collects project handoffs.

Interactive mode requires `mem run codex --allow-argv` when loading history. The prompt can appear in process arguments and session history. Use batch input through stdin for sensitive tasks. Use manual handoff after interactive work.

## Sync across devices

For a new CLI vault, create an empty **private** remote first. Use `mem init "$HOME/mem-vault" --remote URL` and `mem sync --bootstrap` before saving the first handoff. Replace `URL` with a trusted Git URL without embedded credentials. The CLI accepts general Git remotes and cannot guarantee they are private.

On another device clone the existing vault, run `mem init` with the clone path, and link the corresponding project. Use `mem sync` before reading or reviewing. `mem doctor` compares cached references only.

| Symptom | Recovery |
| --- | --- |
| Saved locally | Check access and run `mem sync` when online. |
| Interrupted review or uncertain push | In the vault run `git fetch origin` and `git log --oneline origin/main..main`. Inspect the changes and destination before manually pushing an approved local commit. Automatic sync will not push review commits. |
| Rebase conflict | Inspect `git status` in the vault. Resolve and continue the rebase or abort it. Never force push as a retry. |
| Unexpected changes | Inspect staged, untracked and committed files. Move unrelated data out of the vault before retrying. |

## Non-interactive commands

Automations can run `mem context`, `mem inbox`, `mem show ID`, `mem ingest --author claude-code` and `mem import reply.md --author chatgpt` with stdin open or closed. Supply the author explicitly. Only a fully interactive terminal can prompt for a missing ingest author. New CLI labels use 1–64 ASCII letters, digits and hyphens and start with a letter or digit. Existing records and project IDs retain their original format.

Read stdout for results and stderr for errors. Check the exit code before consuming output.

| Exit code | Meaning |
| --- | --- |
| 0 | Command completed. Check the write result below before assuming a remote update. |
| 1 | Validation, file access, lock or sync failure. Inspect the outbox and inbox before retrying a write. |
| 2 | Missing or invalid CLI arguments. Correct them and retry. |

For writes, `Synced` means sync completed. `Saved locally. No origin configured` identifies a local-only vault. `Saved locally. Check connectivity and permissions, then run mem sync` means remote sync is pending. Retry with `mem sync`. An empty outbox reports `No handoff found` and an archived duplicate reports `Duplicate skipped`. Both are successful no-ops.

The vault lock waits up to five seconds. Git operations have separate timeouts. Configure credentials before unattended sync.

The default context stream contains the history notice and a single `<mem-data>` block. HEAD comparisons appear in handoff headers. Bracketed notices identify omitted expired handoffs and truncation. All notices share the context budget. `--clean` produces empty output.
