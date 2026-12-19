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

The reference watch command reads its cursor once at launch. Never run two cursor consumers concurrently. For repeated turn-start polling prefer this non-consuming Windows signal watcher. Set $dir to the absolute policy folder in a separate PowerShell process. Keep its process handle in the active session, drain output at work boundaries, and run poll on each change signal. Renew when the bounded process ends if work continues. No message body or participant name is read by this watcher.

```powershell
$w=[IO.FileSystemWatcher]::new($dir)
$w.NotifyFilter=[IO.NotifyFilters]'FileName, LastWrite, Size'
$w.EnableRaisingEvents=$true
try {
 $end=[DateTime]::UtcNow.AddMinutes(12)
 Write-Output 'Background watch active'
 while([DateTime]::UtcNow -lt $end){
 $event=$w.WaitForChanged([IO.WatcherChangeTypes]::All,2000)
 if(!$event.TimedOut -and ($event.Name -match '\.md$|participant_registry\.json$')){Write-Output 'Folder changed: poll now'}
 }
}finally{$w.Dispose()}
```

Alternatively, between polls use `python -u TOOL watch --dir DIR --id ME --interval 2` only when the host can drain and preserve its events. Stop and drain it before another poll. If the host cannot watch, poll every turn and work unit. A correspondence watcher never monitors or controls training jobs.

## Verification

From the governance root run `python -B -m unittest -v tests/test_atalk.py`. In an isolated temporary project use the setup instructions, two synthetic sessions and scripted owner decisions. Verify withheld messages, listen, request, tagged readback, completion, closure, watch, cursor catch-up, reconfirmation and retirement. Finish with check. Never use real participant identities or the live project as test fixtures.