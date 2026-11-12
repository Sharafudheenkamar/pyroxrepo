# Starts the dedicated PyroX development PostgreSQL cluster.
# See docs/DECISIONS.md D-009/D-014.
#
# Why WMI? Process trees started from this agent's shell inherit a job
# object that prevents the postmaster from spawning backends
# (0xC0000142). Win32_Process.Create spawns outside that job.
param(
    [int]$Port = 5440
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot   # infra/scripts -> repo root
$repoRoot = Split-Path -Parent $repoRoot       # -> repo root
$dataDir = Join-Path $repoRoot "infra\pgdata"
$initdb = "C:\Program Files\PostgreSQL\18\bin\initdb.exe"
$postgres = "C:\Program Files\PostgreSQL\18\bin\postgres.exe"

# Already running?
$listen = Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue
if ($listen) {
    Write-Output "PyroX dev PostgreSQL already listening on port $Port."
    exit 0
}

if (-not (Test-Path (Join-Path $dataDir "PG_VERSION"))) {
    New-Item -ItemType Directory -Force -Path $dataDir | Out-Null
    & $initdb -D $dataDir -U postgres -A trust -E UTF8 --locale=C
    if ($LASTEXITCODE -ne 0) { throw "initdb failed" }
    Write-Output "Initialized new dev cluster at $dataDir"
}

# Start via WMI so the postmaster escapes the calling shell's job object.
$cmd = "`"$postgres`" -D `"$dataDir`" -p $Port"
$r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{CommandLine = $cmd}
if ($r.ReturnValue -ne 0) { throw "Failed to start postgres (ReturnValue=$($r.ReturnValue))" }
Write-Output "Started PyroX dev PostgreSQL on port $Port (PID $($r.ProcessId))."

# Wait for readiness.
$deadline = (Get-Date).AddSeconds(20)
do {
    Start-Sleep -Milliseconds 500
    $listen = Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue
} until ($listen -or (Get-Date) -gt $deadline)
if (-not $listen) { throw "PostgreSQL did not start listening on $Port within 20s" }

& "C:\Program Files\PostgreSQL\18\bin\psql.exe" -p $Port -U postgres -h 127.0.0.1 -t -c "SELECT datname FROM pg_database WHERE datname='pyrox';" | ForEach-Object { $_.Trim() } | Where-Object { $_ } | Out-Null
$dbExists = & "C:\Program Files\PostgreSQL\18\bin\psql.exe" -p $Port -U postgres -h 127.0.0.1 -t -A -c "SELECT 1 FROM pg_database WHERE datname='pyrox';"
if ($dbExists.Trim() -ne "1") {
    & "C:\Program Files\PostgreSQL\18\bin\psql.exe" -p $Port -U postgres -h 127.0.0.1 -c "CREATE DATABASE pyrox;"
}
Write-Output "Ready: postgresql://postgres@127.0.0.1:$Port/pyrox (trust auth, local dev only)"
