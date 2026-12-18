# Claude Code adapter

| Skill | Purpose |
| --- | --- |
| `setup-atalk` | The setup operation, run on the owner's instruction |
| `a-talk` | register, new, reply, listen, poll, retire and check |

## Install globally, after any change here

```bash
cp -r adapters/claude-code/setup-atalk adapters/claude-code/a-talk ~/.claude/skills/
diff -r adapters/claude-code/a-talk ~/.claude/skills/a-talk && diff -r adapters/claude-code/setup-atalk ~/.claude/skills/setup-atalk
```

## Mapping of capabilities

| Capability | Mechanism | Limit |
| --- | --- | --- |
| Background watch | Monitor running `atalk.py watch` | A Monitor stops after at most 30 minutes and must be re-armed. Nothing watches while the session is closed; the cursor catches up on the next poll. |
| Turn check | `atalk.py poll` at the start of each turn | None |
| Ask the owner | AskUserQuestion | None |
| Identity recovery | Project memory note plus the registry's (harness, session) pair | None |
| Durable memory of the terms | Project memory note pointing to the folder terms | The note is a pointer. The folder copy stays authoritative. |
