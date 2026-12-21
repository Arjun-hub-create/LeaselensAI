# Runs every check for LeaseLens AI and prints one compact block to paste.
# Run from anywhere:  powershell -ExecutionPolicy Bypass -File .\scripts\check_all.ps1
# The database container must be running. The full backend tests take a few minutes.

$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root "backend"
$frontend = Join-Path $root "frontend"
$py = Join-Path $backend ".venv\Scripts\python.exe"

function Tail($lines, $count) {
    ($lines | Select-Object -Last $count | ForEach-Object { "$_" }) -join "`n"
}

Write-Host "Backend: migrations..."
Push-Location $backend
$alembicCurrent = Tail (& $py -m alembic current 2>&1) 2
$alembicCheck = Tail (& $py -m alembic check 2>&1) 3
Write-Host "Backend: ruff..."
$ruffOutput = & $py -m ruff check . 2>&1
$ruffExit = $LASTEXITCODE
Write-Host "Backend: tests (a few minutes)..."
$pytestOutput = & $py -m pytest -q --tb=line 2>&1
$pytestExit = $LASTEXITCODE
Pop-Location

Write-Host "Frontend: build..."
Push-Location $frontend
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
Write-Host "alembic current : $alembicCurrent"
Write-Host "alembic check   : $alembicCheck"
Write-Host "ruff exit code  : $ruffExit"
if ($ruffExit -ne 0) { Write-Host (Tail $ruffOutput 25) }
Write-Host "pytest exit code: $pytestExit"
Write-Host (Tail $pytestOutput 25)
Write-Host "npm build exit  : $buildExit"
if ($buildExit -ne 0) { Write-Host (Tail $buildOutput 25) }
Write-Host "npm lint exit   : $lintExit"
if ($lintExit -ne 0) { Write-Host (Tail $lintOutput 25) }
Write-Host "npm test exit   : $testExit"
Write-Host (Tail $testOutput 25)
Write-Host "================ PASTE TO HERE ================="
