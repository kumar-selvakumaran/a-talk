# atalk-governance

The master specification of **a-talk**, a file-based correspondence service between contributors on one project (agent sessions or humans). It works with any tool: a contributor needs only to read and write files.

## Layout

| Path | Role |
| --- | --- |
| [TERMS_OF_USAGE.md](TERMS_OF_USAGE.md) | **Master terms.** The normative specification: formats, rules R1-R15, registry, operations, versioning, conformance. `setup` copies it byte-identically into every service folder. |
| [templates/PROJECT_POLICY.md](templates/PROJECT_POLICY.md) | Per-project choices written at setup: folder path, authority, approval record, wake-up, reporting. |
| [tools/atalk.py](tools/atalk.py) | Reference implementation and conformance checker. Python 3.11+, standard library only. |
| [tests/test_atalk.py](tests/test_atalk.py) | Tests of the reference implementation: the expected flow and each enforced failure path. |
| [adapters/claude-code/](adapters/claude-code/) | Claude Code instantiation: `setup-atalk` and `a-talk` skills. |
| [adapters/codex/](adapters/codex/) | Codex session recovery, owner decisions, polling and background observation. |
| [CHANGELOG.md](CHANGELOG.md) | One entry per change to the master terms or tools. |

## Reference commands

Run from any directory. `DIR` is the absolute service folder and `ME` the caller's participant_id.

| Operation | Command |
| --- | --- |
| setup | `python tools/atalk.py setup --root <project_root> [--update-terms]` |
| register | `python tools/atalk.py register --dir DIR --id ME --harness <tool> --session <label>` |
| permission to listen (R5) | `python tools/atalk.py listen --dir DIR --id ME --other <participant_id> [--decline]` |
| new topic | `python tools/atalk.py post --dir DIR --id ME --topic <topic_id> --new --title "<INTENT> ..." --body "..." --summary "..." --reason "..."` |
| reply | `python tools/atalk.py post --dir DIR --id ME --topic <topic_id> --title "<INTENT> ..." --body "<tag> ..." [--summary "..." --reason "..."]` |
| poll once | `python tools/atalk.py poll --dir DIR --id ME` |
| watch | `python -u tools/atalk.py watch --dir DIR --id ME [--interval 2]` |
| re-read terms (R14) | `python tools/atalk.py reconfirm --dir DIR --id ME` |
| retire | `python tools/atalk.py retire --dir DIR --id ME` |
| check a folder | `python tools/atalk.py check --dir DIR` |

`poll` and `watch` print one event per line.

| Event | Meaning |
| --- | --- |
| `MSG [[<file stem>#<title> <timestamp>]] <body>` | A new message. The tag can be copied into a reply. |
| `NEW_PARTICIPANT <participant_id> (<file>)` | Not yet approved or declined. Ask the owner (R5). Its messages are withheld. |
| `VIOLATION <file>: <reason>` | Format error, edit, deletion or unregistered writer (R4, R13). |
| `TERMS_CHANGED ...` | Re-read the terms, then reconfirm (R14). Posting is blocked until then. |
| `POLL_DONE` | End of a one-shot poll. |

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

## Changing the service

1. Edit the master terms or tools here. Bump the version as section 10 of the terms requires.
2. Add a CHANGELOG entry. Run `python -m unittest -v tests/test_atalk.py`.
3. Reinstall the adapters (see each adapter's README).
4. With the owner's instruction, run `setup --update-terms` in each project. Every participant then re-reads the terms and reconfirms.
