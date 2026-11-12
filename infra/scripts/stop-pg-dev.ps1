# Stops the dedicated PyroX development PostgreSQL cluster (port 5440).
param([int]$Port = 5440)

$ErrorActionPreference = "Stop"
$owner = Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue |
    Select-Object -First 1 -ExpandProperty OwningProcess
if (-not $owner) {
    Write-Output "No PyroX dev PostgreSQL listening on port $Port."
    exit 0
}
$proc = Get-CimInstance Win32_Process -Filter "ProcessId=$owner"
if ($proc.CommandLine -notlike "*pgdata*") {
    throw "Port $Port is owned by another process (PID $owner); refusing to stop it."
}
Stop-Process -Id $owner -Force
Write-Output "Stopped PyroX dev PostgreSQL (PID $owner)."
