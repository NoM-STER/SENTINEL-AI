@echo off
setlocal
echo =========================================================================
echo       SENTINEL AI - Shutdown Local ML Microservice
echo =========================================================================
echo [INFO] Stopping background SENTINEL ML Inference Service on port 8000...

powershell -Command "
$port = 8000
$tcp = Get-NetTCPConnection -LocalPort $port -ErrorAction SilentlyContinue
if ($tcp) {
    foreach ($conn in $tcp) {
        $proc = Get-Process -Id $conn.OwningProcess -ErrorAction SilentlyContinue
        if ($proc) {
            $isSentinel = $false
            try {
                $res = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/health' -TimeoutSec 1 -ErrorAction Stop
                if ($res.service -eq 'sentinel-ml-inference') { $isSentinel = $true }
            } catch {}
            if (-not $isSentinel) {
                try {
                    $cmd = (Get-CimInstance Win32_Process -Filter \"ProcessId = $($proc.Id)\").CommandLine
                    if ($cmd -match 'server\.py') { $isSentinel = $true }
                } catch {}
            }
            if ($isSentinel) {
                Write-Host ('Terminating SENTINEL ML process {0} (PID: {1}) on port {2}' -f $proc.ProcessName, $proc.Id, $port)
                Stop-Process -Id $proc.Id -Force
                Write-Host '[OK] SENTINEL ML service stopped successfully.'
            } else {
                Write-Host ('[SAFETY] Process {0} (PID: {1}) on port {2} does not match SENTINEL ML; skipping termination.' -f $proc.ProcessName, $proc.Id, $port)
            }
        }
    }
} else {
    Write-Host '[INFO] No process is listening on port 8000.'
}
"

pause
