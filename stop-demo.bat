@echo off
setlocal
echo [INFO] Stopping any background SENTINEL ML Inference Service on port 8000...

powershell -Command "
$port = 8000
$tcp = Get-NetTCPConnection -LocalPort $port -ErrorAction SilentlyContinue
if ($tcp) {
    foreach ($conn in $tcp) {
        $proc = Get-Process -Id $conn.OwningProcess -ErrorAction SilentlyContinue
        if ($proc) {
            Write-Host ('Terminating process {0} (PID: {1}) on port {2}' -f $proc.ProcessName, $proc.Id, $port)
            Stop-Process -Id $proc.Id -Force
        }
    }
    Write-Host '[OK] Service stopped successfully.'
} else {
    Write-Host '[INFO] No process is listening on port 8000.'
}
"

pause
