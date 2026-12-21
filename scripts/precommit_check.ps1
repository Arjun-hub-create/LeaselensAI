# Read-only safety check before sharing the repository. It changes nothing.
# Run:  powershell -ExecutionPolicy Bypass -File .\scripts\precommit_check.ps1

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if ((git rev-parse --is-inside-work-tree 2>$null) -ne 'true') {
    Write-Host "This folder is not a Git repository."
    exit 1
}

# What a plain "git add ." would publish: files already tracked, plus new files that are not ignored.
$files = @(git ls-files --cached --others --exclude-standard) | Where-Object { $_ } | Sort-Object -Unique
$blockers = New-Object System.Collections.Generic.List[string]
$reviews = New-Object System.Collections.Generic.List[string]

$blockRules = @(
    @{ Pattern = '(^|/)\.env$|(^|/)\.env\.(?!example$)'; Why = 'an environment file (settings and passwords)' },
    @{ Pattern = '^storage/'; Why = 'uploaded documents or local data' },
    @{ Pattern = '(^|/)(\.venv|node_modules|pgdata|\.pytest_cache|\.ruff_cache)/'; Why = 'installed packages, caches or database files' },
    @{ Pattern = '\.(pem|key|p12|pfx)$'; Why = 'a key or certificate' },
    @{ Pattern = '^docs/|(^|/)CLAUDE\.md$|(^|/)README_FIRST\.md$|\.docx$'; Why = 'a private planning document (local paths and personal context)' },
    @{ Pattern = 'resume|curriculum'; Why = 'a file that looks like a CV (real personal data)' }
)
foreach ($file in $files) {
    foreach ($rule in $blockRules) {
        if ($file -match $rule.Pattern) { $blockers.Add("$file  ->  $($rule.Why)"); break }
    }
}

foreach ($file in $files) {
    if (-not (Test-Path -LiteralPath $file)) { continue }
    if ((Get-Item -LiteralPath $file).Length -gt 5MB) { $reviews.Add("$file  ->  larger than 5 MB") }
    if ($file -match '\.pdf$') { $reviews.Add("$file  ->  a PDF: only fictional sample files belong in the repository") }
}

$textFiles = @($files | Where-Object {
    $_ -match '\.(py|ts|tsx|js|json|md|yml|yaml|toml|ini|cfg|txt|ps1|sql|html|css)$' -and
    $_ -notmatch '(^|/)package-lock\.json$' -and $_ -notmatch '(^|/)tests/' -and $_ -notmatch '\.test\.' -and
    $_ -ne 'scripts/precommit_check.ps1' -and (Test-Path -LiteralPath $_)
})
if ($textFiles.Count -gt 0) {
    $secretPattern = '(password|passwd|secret|api[_-]?key|token)\s*[:=]\s*["''][^"'']{8,}["'']'
    $pathPattern = '[A-Za-z]:\\(Users|AI Projects|Apps)\\'
    Select-String -LiteralPath $textFiles -Pattern $secretPattern | Select-Object -First 15 |
        ForEach-Object { $reviews.Add("$($_.Path.Replace("$root\", ''))`:$($_.LineNumber)  ->  looks like a hard-coded secret") }
    Select-String -LiteralPath $textFiles -Pattern $pathPattern | Select-Object -First 15 |
        ForEach-Object { $reviews.Add("$($_.Path.Replace("$root\", ''))`:$($_.LineNumber)  ->  a path on your computer") }
}

$ignore = if (Test-Path .gitignore) { Get-Content .gitignore } else { @() }
foreach ($needed in @('.env', 'storage', '.venv', 'node_modules', 'dist', 'pgdata')) {
    if (-not ($ignore | Where-Object { $_ -match [regex]::Escape($needed) })) { $reviews.Add(".gitignore  ->  has no line for $needed") }
}

$past = @(git log --all --oneline -- '*.env' 'storage' 2>$null)

Write-Host ""
Write-Host "================ PASTE FROM HERE ================"
Write-Host "branch: $(git branch --show-current)   remote: $((git remote get-url origin 2>$null))"
Write-Host "files checked: $($files.Count)   uncommitted changes: $(@(git status --short).Count)"
Write-Host ""
Write-Host "BLOCKERS (fix before publishing): $($blockers.Count)"
$blockers | Select-Object -First 25 | ForEach-Object { Write-Host "  $_" }
Write-Host "TO REVIEW: $($reviews.Count)"
$reviews | Select-Object -First 25 | ForEach-Object { Write-Host "  $_" }
if ($past.Count -gt 0) {
    Write-Host "HISTORY: an .env file or the storage folder was committed in the past ($($past.Count) commits)."
    Write-Host "  Anything secret in them must be treated as exposed: change those passwords."
}
Write-Host "================ PASTE TO HERE ================="
if ($blockers.Count -gt 0) { exit 1 }
