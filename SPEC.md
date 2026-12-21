# Mem design and release checks

[Home](README.md) · [Handoffs](docs/handoffs.md) · [History](docs/history.md) · [Security](SECURITY.md)

## Storage contract

The application has one trusted vault path per user, configured in `~/.config/mem/config.toml`. A project link selects an ID, never a vault location. Keep the two repositories separate.

```text
vault/
├── INDEX.md
├── profile.md
├── projects/<id>.md
├── inbox/<timestamp>-<author>-<digest>.md
├── archive/{promoted,rejected}/
└── imports/
    ├── chatgpt.md
    └── dialogues-v1/
        ├── index.json
        └── part-*.jsonl
```

The host writes metadata, checks the four sections, scans for credential patterns, collects Git facts and validates the final size. Unverified working notes expire within seven days. The project outbox supports recovery. An inbox receipt ties automatic writes to specific bytes. Review archives the source and commits any approved addition together.

Context includes the shared profile, project file, eligible personal preference snapshot for the personal project and at most two recent unexpired working records. It excludes proposed items and the dialogue archive. The default budget is 4,000 estimated tokens at four characters per token. Truncation preserves the boundary and flags omissions. HEAD comparisons warn when work has advanced or diverged.

Writers use a local file lock. Automatic sync checks pending commits, rebases on main and retries up to three times after a rejected concurrent push. A conflict stops the operation. Offline inbox commits remain local. Approved edits and imports use separate confirmation and remote checks.

## Validation

Use a disposable user environment and synthetic data. Git tests use temporary repositories and local bare remotes. No GitHub account is required for automated tests.

```sh
uv sync --locked
uv run --locked pytest -q
uv build
```

The [CI workflow](.github/workflows/ci.yml) checks tracked files before running the default Linux suite and an Apple Silicon job. The Mac job validates the standalone Codex download and exercises the sandbox against synthetic loopback responses. It does not test a personal account or a live model.

For full Linux integration coverage, provide a trusted standalone Codex executable through `MEM_TEST_CODEX`, enable `MEM_TEST_SANDBOX=1` on a host with working bubblewrap, and optionally set `MEM_TEST_BASH` to Bash 3.2. The Codex integration tests use a loopback service. Skipped tests do not establish platform support.

Before release, exercise the README from a clean checkout, check the wheel and source archive, verify English prompts, test old caches, and inspect all Git refs and hosted artifacts for private content. On a Mac, use Check first. Use Relay with synthetic data and explicit approval for the live round trip. Never substitute a personal archive for a fixture.

## Next milestone · editable personal notes

The following work is planned. The current release supports search, handoffs and append-only promotion.

1. **Add and list.** Offer search and new-note actions in the daily launcher. Give each note a stable ID, source, timestamp and optional expiry. Keep approved notes separate from raw dialogue rows.
2. **Update and retire.** Preview the exact change and remote. Supersede one selected note after confirmation. Preserve provenance and exclude retired or expired versions from current context.
3. **Verify across devices.** Test duplicate submissions, stale previews, conflicting edits and offline recovery on two temporary clones. A successful change must be visible after sync on the second clone without modifying the imported archive.

Defer a hosted service, vector search and automatic preference inference until a concrete retrieval problem justifies them.
