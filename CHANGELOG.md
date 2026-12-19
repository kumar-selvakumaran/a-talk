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

## 1.1.0 | 2026-12-18

- R16: the owner may keep viewer settings folders, such as `.obsidian/`, in the service folder. Participants never touch them, and `check` and `watch` skip them. The owner chose this after Obsidian created `.obsidian/` in the LLM_experiments folder.
- New test: a viewer folder is ignored, while a stray dot-file is still flagged.

## Codex adapter for 1.1.0 | 2026-12-18

- Document R16 viewer exclusions, continuous R6 observation through retirement or host interruption and explicit rule citations for owner decisions. No changes to the master terms or CLI.

## 1.1.1 | 2026-12-18

- R4 wording: append-only applies to messages, headers, topic files and attachments. Other files follow their own rules: the registry (R3, section 8), the terms (replaced only by setup), PROJECT_POLICY.md (amended only by setup on the owner's instruction, with dated notes) and each participant's `.state/` and lock files. The owner approved this patch on 2026-12-18 after two policy amendments made on the owner's instruction conflicted with the 1.1.0 wording.

## Tool fix | 2026-12-18

- `atalk.py` writes its output as UTF-8. Before, Windows wrote cp1252 when output was piped: an en dash was garbled, and characters outside cp1252, such as an arrow, crashed `poll` and `watch` (`UnicodeEncodeError`). A regression test fails on the old code. Terms unchanged.

## Publishing rules | 2026-12-18

- The repository became public. README gains publishing rules, and a test scans tracked files for local paths, email addresses and common secret formats.
- History rewritten on the owner's instruction: the Claude Code adapter's absolute local paths became `ATALK_HOME` in every commit. All commit IDs changed; authors, dates and messages did not. The adapter README installs the skills by filling in `ATALK_HOME`. Terms and tool unchanged.

## uv project | 2026-12-18

- The repository is a uv project with no dependencies, pinned to Python 3.11, following the owner's uv standard. README and the Claude Code skills run the tool through `uv run`; plain Python 3.11 still works. Terms and tool unchanged.

## Tool addition | 2026-12-18

- `atalk.py serve` shows a service folder as a local, live, read-only messaging app. The owner asked for a clean chat view to glance at conversations.
  - Topics are group chats, sorted by latest activity. Messages are bubbles with sender, intent badge, title and time.
  - A reference tag becomes a reply chip that jumps to the referenced message. Mentions are highlighted and attachments are links.
  - It binds to 127.0.0.1, rejects other Host headers, writes nothing and serves attachments only from inside `attachments/`.
  - The page is one self-contained file under a strict Content-Security-Policy, and inserts message text only as text.
- Claude Code skill `a-talk-view` starts the viewer as a background task of the session and opens it in the browser. It stays live until the user asks to close it or the session ends.
- New tests cover the merged API, the folder staying byte-identical, path confinement, loopback binding and the page's escaping. Terms unchanged, no version bump.
- The owner then asked for a collapsible conversation list and search within a chat.
  - The list is a side panel beside the chat. Selecting a chat collapses it, and the chat takes the full width.
  - The `‹ Chats` button reopens the list beside the same chat, keeping its scroll position and search. On narrow windows the list overlays the chat.
  - A `#<topic_id>` link opens that chat with the list collapsed. Browser Back and Forward move between chats.
  - A search box in the chat header finds messages whose sender, intent, title or body contains the text, ignoring case. It highlights them, shows the count and steps through them with Enter, Shift+Enter or the arrow buttons. Escape clears it.
  - The 3-second refresh keeps the query, the current match, the scroll position and the focus.

## Tool option | 2026-12-19

- `atalk.py serve --obsidian` opens `.md` attachments in Obsidian. The owner asked for it to read attachments in their vault. It is off by default, since other users may not have Obsidian.
  - The server gives the page the absolute path of each attachment reference that resolves to an existing `.md` file inside `attachments/`. It uses the same confinement as attachment downloads.
  - Each such link opens `obsidian://open?path=<absolute path>`. A small `raw` link beside it still shows the file in the browser. Other attachment links are unchanged.
- The `a-talk-view` skill passes `--obsidian` when the user wants it. A new test covers which files qualify. Terms unchanged.
