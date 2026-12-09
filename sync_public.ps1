# Sync the current snapshot of `main` to the `public` branch and push it as GitHub `main`.
# The public repo only ever holds snapshot commits (no development history): early history
# contained real hydrological data that must not be published.
#   .\sync_public.ps1           -> commit the snapshot (if anything changed) and push
#   .\sync_public.ps1 -WhatIf   -> show what would change, touch nothing
# Pure ASCII source on purpose (PS 5.1 parses UTF-8-without-BOM comments as ANSI).
param([switch]$WhatIf)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root
$cur = (git branch --show-current)
if ($cur -ne 'main') { throw "run this from the 'main' branch (current: $cur)" }
$dirty = @(git status --porcelain)
if ($dirty.Count -gt 0) { throw "working tree has uncommitted changes; commit or stash first" }
git checkout -q public
try {
    git read-tree -u --reset main
    git diff --cached --quiet; $changed = ($LASTEXITCODE -ne 0)
    if ($WhatIf) {
        if ($changed) { git diff --cached --stat | Select-Object -Last 5 } else { Write-Output "nothing to sync" }
    } else {
        $sha = (git rev-parse --short main)
        if ($changed) { git commit -q -m ("sync from main " + $sha); Write-Output ("committed snapshot of main " + $sha) }
        git push -q origin public:main
        if ($changed) { Write-Output "pushed -> https://github.com/freeskychenjun/single-html-report (main)" } else { Write-Output "pushed (no changes)" }
    }
} finally {
    git checkout -q main
}
