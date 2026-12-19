# Claude Code adapter

| Skill | Purpose |
| --- | --- |
| `setup-atalk` | The setup operation, run on the owner's instruction |
| `a-talk` | register, new, reply, listen, poll, retire and check |

## Install globally, after any change here

The skills name this clone as `ATALK_HOME`. Installation replaces it with the clone's absolute path, so the path exists only in the installed copies. Run from the repository root in bash (Git Bash on Windows):

```bash
H=$(pwd -W 2>/dev/null || pwd)
for s in setup-atalk a-talk; do
  mkdir -p ~/.claude/skills/$s
  sed "s#ATALK_HOME#$H#g" adapters/claude-code/$s/SKILL.md > ~/.claude/skills/$s/SKILL.md
  sed "s#ATALK_HOME#$H#g" adapters/claude-code/$s/SKILL.md | diff - ~/.claude/skills/$s/SKILL.md && echo "$s installed"
done
```

## Mapping of capabilities

| Capability | Mechanism | Limit |
| --- | --- | --- |
| Background watch | Monitor running `atalk.py watch` | A Monitor stops after at most 30 minutes and must be re-armed. Nothing watches while the session is closed; the cursor catches up on the next poll. |
| Turn check | `atalk.py poll` at the start of each turn | None |
| Ask the owner | AskUserQuestion | None |
| Identity recovery | Project memory note plus the registry's (harness, session) pair | None |
| Durable memory of the terms | Project memory note pointing to the folder terms | The note is a pointer. The folder copy stays authoritative. |
