param([string]$Exe = ".winbuild\DouAI-3.0.0-Windows-x64.exe")
$ErrorActionPreference = "Stop"
$binary = (Resolve-Path -LiteralPath $Exe).Path
$profileDir = Join-Path (Split-Path -Parent $binary) 'check profile'
if (Test-Path -LiteralPath $profileDir) { throw "A test profile already exists" }
$env:DOUAI_HOME = $profileDir
$env:DOUAI_NO_BROWSER = "1"
$env:DOUAI_PORT = "18437"
$env:Path = "$env:SystemRoot\System32;$env:SystemRoot"
$base = "http://127.0.0.1:18437/api"
$headers = @{"X-Client"=[guid]::NewGuid().ToString('N')}
$game = [guid]::NewGuid().ToString('N')
function Read-LocalDouAI($route) {
    Invoke-RestMethod -Uri "$base/$route" -TimeoutSec 5 -Headers $headers
}
function Send-LocalDouAI($route, $body) {
    Invoke-RestMethod -Uri "$base/$route" -Method Post -Headers $headers -Body ($body | ConvertTo-Json) -ContentType 'application/json' -TimeoutSec 30
}
foreach ($round in 1,2) {
    $watch = [Diagnostics.Stopwatch]::StartNew()
    $proc = Start-Process -FilePath $binary -WindowStyle Hidden -PassThru
    try {
        $ok=$false
        while ($watch.Elapsed.TotalSeconds -lt 220) {
            if ($proc.HasExited){ throw "Launcher terminated: $($proc.ExitCode)" }
            Start-Sleep -Milliseconds 750
            if (!(Test-Path -LiteralPath "$profileDir\runtime-3.0.0\complete")){continue}
            try { $ok = (Read-LocalDouAI "health").model_ready } catch {continue}
            if ($ok) {break}
        }
        if (!$ok){throw "Launch timed out"}
        Write-Output "Launch $round ready after $($watch.Elapsed.TotalSeconds)s"
        $status=Read-LocalDouAI 'model/status'
        if ($status.device -ne "cpu" -or $status.roles.Count -ne 3) { throw 'Models not ready' }
        if ((Invoke-WebRequest 'http://127.0.0.1:18437/' -UseBasicParsing).StatusCode -ne 200) { throw 'No frontend' }
        if ($round -eq 1) {
            $duplicate=Start-Process -FilePath $binary -WindowStyle Hidden -PassThru
            if (!$duplicate.WaitForExit(12000)) {throw "Duplicate instance stayed open"}
            $state=Send-LocalDouAI 'game/create' @{game_id=$game;hand='33445566778899JQK';bottom='A2D';my_position='landlord'}
            $result=Read-LocalDouAI "game/$game/recommend?version=1"
            if ($result.options.Count -ne 3 -or $result.count -ne 41) {throw 'Recommendation failed'}
            Write-Output "Actions $($result.count), top $($result.options[0].cards), $($result.elapsed_ms)ms"
            $null=Send-LocalDouAI "game/$game/action" @{player='landlord';version=1;cards='Q'}
        } else {
            $state=Read-LocalDouAI "game/$game"
            if ($state.state_version -ne 2 -or $state.target -ne 'Q') {throw 'Restore failed'}
            Write-Output 'Restore OK'
        }
    } finally {
        if (!$proc.HasExited) {
            if (!$proc.CloseMainWindow() -or !$proc.WaitForExit(10000)) {
                Stop-Process -Id $proc.Id
                Write-Output 'Window hidden, checking pipe-close recovery'
            }
        }
    }
    Start-Sleep -Seconds 2
    if (Get-NetTCPConnection -State Listen -LocalPort 18437 -ErrorAction SilentlyContinue) {throw 'Orphaned service'}
    Write-Output "Server stopped"
}
