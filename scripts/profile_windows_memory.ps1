# Read-only Tenno process-tree sample. Run with the main Electron PID after
# opening the installed app; redirect stdout to CSV if desired. No command
# lines, window titles, screenshots, account data, or network requests.
param(
    [Parameter(Mandatory=$true)][ValidateRange(1,2147483647)][int]$RootPid,
    [ValidateRange(1,3600)][int]$Seconds=120,
    [ValidateRange(100,10000)][int]$IntervalMs=1000
)
$ErrorActionPreference='Stop'
$root=Get-Process -Id $RootPid
$start=$root.StartTime
$timer=[Diagnostics.Stopwatch]::StartNew()
'timestamp_utc,elapsed_ms,pid,parent_pid,name,private_bytes,working_set_bytes'
while ($timer.Elapsed.TotalSeconds -lt $Seconds) {
    $tick=$timer.ElapsedMilliseconds
    try { if ((Get-Process -Id $RootPid).StartTime -ne $start) { break } }
    catch { break }
    # Explicit properties: never collect or output process command lines.
    $processes=@(Get-CimInstance Win32_Process -Property ProcessId,ParentProcessId,Name)
    $ids=[Collections.Generic.HashSet[int]]::new()
    [void]$ids.Add($RootPid)
    do {
        $more=$false
        foreach ($p in $processes) {
            if ($ids.Contains([int]$p.ParentProcessId) -and $ids.Add([int]$p.ProcessId)) { $more=$true }
        }
    } while ($more)
    $stamp=[DateTime]::UtcNow.ToString('o')
    foreach ($p in $processes) {
        if (-not $ids.Contains([int]$p.ProcessId)) { continue }
        try {
            $sample=Get-Process -Id $p.ProcessId -ErrorAction Stop
            $name=$sample.ProcessName.Replace('"','""')
            '{0},{1},{2},{3},"{4}",{5},{6}' -f $stamp,$tick,$p.ProcessId,$p.ParentProcessId,$name,$sample.PrivateMemorySize64,$sample.WorkingSet64
        } catch { } # OCR children can exit between enumeration and sampling.
    }
    $left=$IntervalMs-($timer.ElapsedMilliseconds-$tick)
    if ($left -gt 0) { Start-Sleep -Milliseconds $left }
}
# Private bytes can be added across processes. Working set includes shared
# pages: compare per PID, do NOT sum it as application RAM. Actual sampling
# times are in elapsed_ms; CIM cost may exceed very short intervals.
