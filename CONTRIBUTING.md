# Contributing to Mem

[Home](README.md) · [Design](SPEC.md) · [Security](SECURITY.md) · [Open issues](https://github.com/M0n4GPT/mem/issues)

## Before you share anything

Use fictional projects, messages and identities. Public issues, commits and CI logs are searchable. Keep real exports, prompts, repository URLs containing credentials, private paths and shell transcripts out of reports. For a suspected vulnerability, [report it privately](SECURITY.md#report-a-vulnerability).

For a bug, include your OS, Python and Mem versions, a minimal synthetic input, the command, expected outcome and observed behavior. For a proposal, describe the task and explain which data would be read, saved or sent.

## Build from source

Fork the repository, clone your fork and create a topic branch from the current `main`. Use Git, Python 3.11+ and [uv](https://docs.astral.sh/uv/getting-started/installation/). From the repository root run the following.

```sh
uv sync --locked
uv run --locked pytest -q -rs
uv build
```

The standard suite uses temporary directories, local bare repositories and synthetic inputs. Optional checks need a standalone Codex executable and working sandbox. See [validation](SPEC.md#validation). CI runs the expanded suite on Apple Silicon using a local model simulator. Never supply personal sign-in data to tests.

## Find the right files

| Change | Start here |
| --- | --- |
| Commands and project links | `src/mem/cli.py`, `config.py` |
| Context, review and Git | `src/mem/context.py`, `review.py`, `gitsync.py` |
| History import and search | `src/mem/archive.py`, `dialogues.py`, `search.py` |
| Agent isolation and launch | `src/mem/isolation.py`, `runner.py`, `adapters.py` |
| Mac entry points and supporting tools | `macOS/`, `Mem.command`, `scripts/` |
| Examples and verification | `docs/`, `tests/`, `.github/workflows/ci.yml` |

## Submit a change

1. Keep the change focused. Add a regression test and update the relevant English guide. Document user-visible changes under **Unreleased** in [the changelog](CHANGELOG.md), adding that heading when needed.
2. Stage only the intended files. Inspect the staged diff and run both checks below **before pushing**.

   ```sh
   git diff --cached --check
   python3 -I scripts/check_privacy.py
   ```

3. Review anything the scanner cannot detect, including personal details in examples, file names and commit metadata. Never include a real vault in a fixture.
4. Open a pull request against `main`. Describe the behavior, tests run, skipped checks and any change to permissions, synchronization or data retention.

The [MIT license](LICENSE) covers this project. Preserve required notices and identify any third-party code you introduce.
