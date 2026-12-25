# Runs every check for LeaseLens AI and prints one compact block to paste.
# Run from anywhere:  powershell -ExecutionPolicy Bypass -File .\scripts\check_all.ps1
# If the database is not reachable, the steps that need it are skipped with a clear message.

$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root "backend"
$frontend = Join-Path $root "frontend"
$py = Join-Path $backend ".venv\Scripts\python.exe"
$dbPort = 5434

function Tail($lines, $count) {
    ($lines | Select-Object -Last $count | ForEach-Object { "$_" }) -join "`n"
}

function Test-Port($hostname, $port) {
    try {
        $client = New-Object System.Net.Sockets.TcpClient
        $connected = $client.ConnectAsync($hostname, $port).Wait(3000) -and $client.Connected
        $client.Close()
        return $connected
    } catch { return $false }
}

$dbUp = Test-Port "127.0.0.1" $dbPort
$skip = "SKIPPED: the database is not reachable on port $dbPort. Start Docker Desktop, then run: docker compose -f infra/docker-compose.yml --env-file backend/.env start"

Push-Location $backend
if ($dbUp) {
    Write-Host "Backend: migrations..."
    $alembicCurrent = Tail (& $py -m alembic current 2>&1) 2
    $alembicCheck = Tail (& $py -m alembic check 2>&1) 3
} else { $alembicCurrent = $skip; $alembicCheck = $skip }
Write-Host "Backend: ruff..."
$ruffOutput = & $py -m ruff check . 2>&1
$ruffExit = $LASTEXITCODE
if ($dbUp) {
    Write-Host "Backend: tests (several minutes)..."
    $pytestOutput = & $py -m pytest -q --tb=line --maxfail=25 2>&1
    $pytestExit = $LASTEXITCODE
} else { $pytestOutput = $skip; $pytestExit = "skipped" }
Pop-Location

Push-Location $frontend
Write-Host "Frontend: build..."
$buildOutput = & npm run build 2>&1
$buildExit = $LASTEXITCODE
Write-Host "Frontend: lint..."
$lintOutput = & npm run lint 2>&1
$lintExit = $LASTEXITCODE
Write-Host "Frontend: tests..."
$testOutput = & npm test 2>&1
$testExit = $LASTEXITCODE
Pop-Location

Write-Host ""
Write-Host "================ PASTE FROM HERE ================"
Write-Host "database reachable: $dbUp"
Write-Host "alembic current : $alembicCurrent"
Write-Host "alembic check   : $alembicCheck"
Write-Host "ruff exit code  : $ruffExit"
if ($ruffExit -ne 0) { Write-Host (Tail $ruffOutput 25) }
Write-Host "pytest exit code: $pytestExit"
Write-Host (Tail $pytestOutput 30)
Write-Host "npm build exit  : $buildExit"
if ($buildExit -ne 0) { Write-Host (Tail $buildOutput 25) }
Write-Host "npm lint exit   : $lintExit"
if ($lintExit -ne 0) { Write-Host (Tail $lintOutput 25) }
Write-Host "npm test exit   : $testExit"
Write-Host (Tail $testOutput 12)
Write-Host "================ PASTE TO HERE ================="
