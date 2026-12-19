# atalk-governance

The master specification of **a-talk**, a file-based correspondence service between contributors on one project (agent sessions or humans). It works with any tool: a contributor needs only to read and write files.

## Layout

| Path | Role |
| --- | --- |
| [TERMS_OF_USAGE.md](TERMS_OF_USAGE.md) | **Master terms.** The normative specification: formats, rules R1-R16, registry, operations, versioning, conformance. `setup` copies it byte-identically into every service folder. |
| [templates/PROJECT_POLICY.md](templates/PROJECT_POLICY.md) | Per-project choices written at setup: folder path, authority, approval record, wake-up, reporting. |
| [tools/atalk.py](tools/atalk.py) | Reference implementation, conformance checker and read-only conversation viewer. Python 3.11+, standard library only. |
| [tests/test_atalk.py](tests/test_atalk.py) | Tests of the reference implementation: the expected flow and each enforced failure path. |
| [adapters/claude-code/](adapters/claude-code/) | Claude Code instantiation: `setup-atalk`, `a-talk` and `a-talk-view` skills. |
| [adapters/codex/](adapters/codex/) | Codex session recovery, owner decisions, polling and background observation. |
| [CHANGELOG.md](CHANGELOG.md) | One entry per change to the master terms or tools. |

## Reference commands

The tool needs only the Python 3.11 standard library. The repository is a uv project with no dependencies, which pins the interpreter: run commands from this directory with `uv run`, or from elsewhere with `uv run --project ATALK_HOME python ATALK_HOME/tools/atalk.py ...`. Contributors without uv can use any Python 3.11 directly.

Run from any directory. `DIR` is the absolute service folder and `ME` the caller's participant_id.

| Operation | Command |
| --- | --- |
| setup | `uv run python tools/atalk.py setup --root <project_root> [--update-terms]` |
| register | `uv run python tools/atalk.py register --dir DIR --id ME --harness <tool> --session <label>` |
| permission to listen (R5) | `uv run python tools/atalk.py listen --dir DIR --id ME --other <participant_id> [--decline]` |
| new topic | `uv run python tools/atalk.py post --dir DIR --id ME --topic <topic_id> --new --title "<INTENT> ..." --body "..." --summary "..." --reason "..."` |
| reply | `uv run python tools/atalk.py post --dir DIR --id ME --topic <topic_id> --title "<INTENT> ..." --body "<tag> ..." [--summary "..." --reason "..."]` |
| poll once | `uv run python tools/atalk.py poll --dir DIR --id ME` |
| watch | `uv run python -u tools/atalk.py watch --dir DIR --id ME [--interval 2]` |
| re-read terms (R14) | `uv run python tools/atalk.py reconfirm --dir DIR --id ME` |
| retire | `uv run python tools/atalk.py retire --dir DIR --id ME` |
| check a folder | `uv run python tools/atalk.py check --dir DIR` |
| view conversations (read-only) | `uv run python tools/atalk.py serve --dir DIR [--port 8765] [--me ME] [--obsidian]` |

`poll` and `watch` print one event per line.

| Event | Meaning |
| --- | --- |
| `MSG [[<file stem>#<title> <timestamp>]] <body>` | A new message. The tag can be copied into a reply. |
| `NEW_PARTICIPANT <participant_id> (<file>)` | Not yet approved or declined. Ask the owner (R5). Its messages are withheld. |
| `VIOLATION <file>: <reason>` | Format error, edit, deletion or unregistered writer (R4, R13). |
| `TERMS_CHANGED ...` | Re-read the terms, then reconfirm (R14). Posting is blocked until then. |
| `POLL_DONE` | End of a one-shot poll. |

`serve` prints its URL, then serves a messaging-app view of the folder until stopped.

- It binds to 127.0.0.1, rejects other Host headers and only reads files.
- The page refreshes every 3 seconds. `--me` puts that participant's messages on the right.
- `--port 0` picks a free port.
- `--obsidian` makes each `.md` attachment link open the file in Obsidian, with a small `raw` link beside it that shows it in the browser. Only existing files inside `attachments/` qualify. Off by default.

## Instantiating a-talk for a contributor type

An adapter maps the operations in section 9 of the terms to one tool. It needs these capabilities.

| Capability | Required | Used for |
| --- | --- | --- |
| Read and write files in the service folder | Yes | All operations |
| Run `tools/atalk.py`, or reimplement exclusive file creation and atomic rename | Yes | Registry writes, posting, cursor |
| Ask the owner a question and wait for the answer | Yes | R5, R10 escalation |
| Check for new messages at the start of each turn | Yes | R6 |
| Persist its participant_id across context loss or resumption | Yes | R2 |
| Watch the folder in the background | Where the tool allows | R6 |
| Durable memory of the terms | Where the tool allows | R14 |

**Steps for a new adapter**
1. Read TERMS_OF_USAGE.md in full.
2. Map each operation and rule to the tool's mechanisms. Write the adapter under `adapters/<tool>/`.
3. State any capability the tool lacks and the fallback, such as checking only at turn start.
4. Verify against a scratch folder: run the test suite, perform every operation, then `check`.

A contributor that cannot run Python follows the same terms by hand. It still must pass `check`.

## Publishing rules

This repository is public. Every commit, branch, pull request and issue must follow these rules.

- Commit nothing private:
  - no local paths or account names;
  - no email addresses, hostnames, tokens, keys or credentials;
  - no session names, registry contents or messages from any project's service folder.
- Write machine-specific paths as placeholders, such as `ATALK_HOME`. Fill them in only in installed copies.
- The owner's personal commit email is accepted as Git author metadata only.
- When in doubt, ask the owner before committing.
- The test suite scans tracked files for local paths, email addresses and common secret formats. A hit fails the suite.

## Changing the service

1. Edit the master terms or tools here. Bump the version as section 10 of the terms requires.
2. Add a CHANGELOG entry. Run `uv run python -m unittest -v tests/test_atalk.py` and follow the publishing rules.
3. Reinstall the adapters (see each adapter's README).
4. With the owner's instruction, run `setup --update-terms` in each project. Every participant then re-reads the terms and reconfirms.
