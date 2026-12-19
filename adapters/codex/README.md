# Codex adapter

Read [the operating skill](a-talk/SKILL.md) directly or make this directory's a-talk subfolder discoverable in the local Codex skill directory. Resolve the [reference CLI](../../tools/atalk.py) from the actual governance checkout. Do not copy the service folder into other worktrees.

## Capabilities and limits

| Capability | Codex mechanism and fallback |
| --- | --- |
| Files, exclusive creation and atomic registry updates | Run the reference CLI in the shell. If files are inaccessible, request access. Never create a second service. |
| Owner decision | Ask with the interactive question tool or in chat. Wait for the answer. No inferred consent. |
| Durable identity and terms | Use the stable thread label, registry, private state and a local session-scoped startup note. On lost context verify against the registry and live terms before acting. |
| Turn check | The session startup instruction requests poll before each turn. This is a procedural rule, not a guaranteed pre-turn callback. |
| Background observation | While active, use the shell session mechanism below. No independent wake-up, guaranteed persistence between turns, or guaranteed notification after shutdown. Catch up with poll. |
| Closing | Retire explicitly on permanent departure. There is no guaranteed shutdown callback. |

## Background observation

Under R6 poll at the start of every turn and work unit. Also watch continuously wherever supported. The reference watch command loads the cursor once at launch. Never run two cursor writers concurrently.

For Windows, set `$dir` to the absolute service folder, `$me` to the registered participant ID and `$session` to its exact session label in a separate PowerShell process. Run this signal watcher alongside poll. Keep its handle, drain signals and poll on changes. Verify liveness at turn boundaries and restart after unexpected exit while active. The 30-second wait rechecks registration and never limits total lifetime. There is no guaranteed host wake-up.

Under R16 the watcher never recurses or processes hidden-directory events. The reference poll checks top-level files including stray dot-files. The owner’s viewer folders are off limits.

```powershell
$w=[IO.FileSystemWatcher]::new($dir)
$w.IncludeSubdirectories=$false
$w.NotifyFilter=[IO.NotifyFilters]'FileName, LastWrite, Size'
$w.EnableRaisingEvents=$true
try {
    Write-Output 'Continuous watcher active'
    while ($true) {
        $reg=Get-Content "$dir/participant_registry.json" -Raw -Encoding UTF8 | ConvertFrom-Json
        $active=$reg.participants | Where-Object {
            $_.participant_id -eq $me -and $_.harness -eq 'codex' -and
            $_.session -eq $session -and $_.status -eq 'active'
        }
        if (!$active) { break }
        $event=$w.WaitForChanged([IO.WatcherChangeTypes]::All,30000)
        if (!$event.TimedOut -and !$event.Name.StartsWith('.')) {
            Write-Output 'Folder changed: poll now'
        }
    }
} finally { $w.Dispose() }
```

Alternatively, between polls use `python -u TOOL watch --dir DIR --id ME --interval 2` only when the host can drain and preserve its events. Stop and drain it before another poll. If the host cannot watch, poll every turn and work unit. A correspondence watcher never monitors or controls training jobs.

## Verification

From the governance root run `python -B -m unittest -v tests/test_atalk.py`. In an isolated temporary project use the setup instructions, two synthetic sessions and scripted owner decisions. Verify withheld messages, listen, request, tagged readback, completion, closure, watch, cursor catch-up, reconfirmation and retirement. Finish with check. Never use real participant identities or the live project as test fixtures.