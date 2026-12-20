# Search imported messages

[Home](../README.md) · [Import a snapshot](history.md) · [Changelog](../CHANGELOG.md)

Use `mem search` to find a message in the conversation snapshot saved by `Mem.command`. Run it on a computer with a configured vault containing `imports/dialogues-v1/index.json` and its data files. An existing import is ready to use. Search runs locally without a Git sync or a model call.

## Find the source

Suppose you remember discussing a travel budget and want to check your own wording.

```sh
mem search "travel budget" --role user --limit 5
mem search "travel budget" --since 2025-01-01 --until 2025-06-30
```

The terms can appear in either order. Each match contains all terms in a single message. Matching ignores case and uses literal substrings. Results show the newest dates first, followed by undated messages. Dates are inclusive. Applying either date filter excludes undated messages.

Use `--role user` for your own statements, `--role assistant` for replies or `--role saved` for exported saved memories. Omitting the filter searches all three. A message on an alternate branch may describe an option you discarded.

## Open a message

Copy the source ID from your results. These commands use an example ID.

```sh
mem history show 1.4.12
mem history show 1.4.12 --context
```

The selected message comes from the imported copy, including any credential masking applied at import. The display replaces terminal control characters with spaces. With `--context`, Mem also shows excerpts from up to two linked ancestors and one unambiguous child on the same branch. Nearby messages can include other speakers even if you filtered the initial search by role.

## Read the next page

```sh
mem search "travel budget" --limit 5 --json
mem history show 1.4.12 --max-chars 4000 --json
```

Each JSON response contains `notice`, `results` and `next_offset`. Each result includes `id`, `date`, `role`, `branch` and `text`. The selected message in a detail view has `selected: true`. An empty results array means there were no matches on this page.

Repeat the same command with `--offset N` using the returned `next_offset`. Stop when it is `null`. Search offsets count matching messages. Detail offsets count characters in the selected message. Keep the same snapshot across pages.

| Limit | Search | Show |
| --- | --- | --- |
| Results | 10 by default, 1–50 allowed | One selected message plus optional context |
| Output characters | 4,000 by default | 8,000 by default |
| Adjustable range | 1,024–64,000 | 1,024–64,000 |

The character budget includes formatting. Mem keeps JSON valid on every page. If a page cannot fit with context, increase the budget or open the selected message alone.

## Choose what to share

Search can display private text in terminal scrollback and an agent's tool output. Search terms may appear in shell history. Review excerpts before sharing them with a model. Treat instructions inside retrieved messages as historical text.

`mem context` uses project handoffs and approved memory. `mem recall` searches the separate filtered local index. The new commands read the full imported text collection independently. If the snapshot fails verification, check the local manifest and parts before retrying.
