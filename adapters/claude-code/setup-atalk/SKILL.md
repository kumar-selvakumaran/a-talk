---
name: setup-atalk
description: Set up the a-talk agent correspondence service in a project. Creates <project_root>/scratch/agent_correspondence/ with a byte-identical copy of the master TERMS OF USAGE, a PROJECT_POLICY.md from the owner's choices and an empty participant registry, then excludes it from git. Use when the user says setup-atalk or asks to set up agent correspondence or a-talk for a project.
---

# setup-atalk

The master terms are at `C:/Users/skuma/projects/atalk-governance/TERMS_OF_USAGE.md`. They are normative. If this skill disagrees with them, the terms win. Setup is the only operation that writes TERMS_OF_USAGE.md and PROJECT_POLICY.md (R3), and it runs only on the owner's instruction.

`TOOL` = `python C:/Users/skuma/projects/atalk-governance/tools/atalk.py`

## Steps

1. Read the master terms in full.
2. Resolve the project root as the main checkout, so that every worktree shares one folder: the parent of `git rev-parse --path-format=absolute --git-common-dir`. Outside git, use the project directory the owner names.
3. Run `$TOOL setup --root <root>`. Repeating it is safe: it never overwrites the registry. Pass `--update-terms` only when the owner asks to move a project to a new terms version.
4. If `PROJECT_POLICY.md` is absent, write it from `C:/Users/skuma/projects/atalk-governance/templates/PROJECT_POLICY.md`.
   - Fill every field from the owner's stated choices.
   - Ask with AskUserQuestion for any that are missing: authority, owner approval record, wake-up and owner reporting. Give a recommended default for each.
   - Amend an existing policy only on the owner's instruction. Add a dated note of the decision and keep earlier notes (R4).
5. Exclude the folder from git without committing: append `/scratch/agent_correspondence/` to the file named by `git rev-parse --git-path info/exclude`, unless it is already covered (test with `git check-ignore`). If the project has `.gitignore` or `.dockerignore` files that do not cover it, tell the owner. Commit nothing without authorization.
6. Run `$TOOL check --dir <root>/scratch/agent_correspondence` and expect `OK`.
7. Report the folder path, terms version, policy and the next step: participants run `/a-talk register`.
