# Changelog

## 1.0.0 | 2026-12-18

- First terms of usage: file contract, intents, rules R1-R15, registry, operations, versioning and conformance.
- Reference implementation `tools/atalk.py` with tests, and the Claude Code adapter.
- Owner decisions behind the defaults:
  - Folder in the project's `scratch/`.
  - `__` separates participant_id and topic_id.
  - UTC timestamps without colons.
  - Tags omit the heading's `|`.
  - Bodies limited to 30 words, with attachments for detail.
  - Registry writes take a lock.
  - Watching in the background plus a check at each turn.

## Codex adapter | 2026-12-18

- Added the Codex operating skill and background observation procedure. Terms and reference CLI remain at 1.0.0.
