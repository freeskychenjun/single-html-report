# Publish single-html-report: copy ONLY the distributable files to the install dir (~/.agents/skills).
# Dev-only stuff (tests/, .git, examples/*/dist, examples/*/shots, docs) never ships.
#
#   .\publish.ps1                     -> deploy to $DefaultTarget
#   .\publish.ps1 -Target <dir>       -> deploy elsewhere (needs -Force unless the path looks like <...\skills\<name>)
#   .\publish.ps1 -WhatIf             -> print what would be copied / removed, touch nothing
#
# Safety model (same as wps-office-cooperate/publish.ps1):
#   * the target must look like a skills install dir ("<...>\skills\<name>") unless -Force is given,
#     because this script removes files that are not part of the package;
#   * the new package is staged next to the target and only moved into place AFTER every source file
#     was copied successfully.
#
# Pure ASCII source on purpose (PS 5.1 parses it regardless of code code page).

param(
    [string]$Target = (Join-Path $env:USERPROFILE ".agents\skills\single-html-report"),
    [switch]$Force,
    [switch]$WhatIf,
    [switch]$Test   # run the regression suite first (browser tests required) and abort on failure
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path

# Fixed files + recursive dirs. examples/xiushui ships its template, data, assets and README (not dist/shots);
# examples/spec ships views.json + payload.json + assets (its dist/shots also stay behind).
$includes = @('SKILL.md', 'README.md', 'LICENSE', 'reference\README.md', 'examples\xiushui\README.md', 'examples\xiushui\template.html', 'examples\xiushui\views.html', 'examples\xiushui\business.js', 'examples\xiushui\make_template.py')
foreach ($dir in @('scripts', 'templates', 'vendor', 'examples\xiushui\data', 'examples\xiushui\assets', 'examples\spec')) {
    $includes += @(Get-ChildItem -LiteralPath (Join-Path $root $dir) -Recurse -File | Where-Object { $_.FullName -notmatch '__pycache__|\.pyc$|\\dist\\|\\shots\\' } | ForEach-Object { $_.FullName.Substring($root.Length).TrimStart('\') })
}

# ---------------------------------------------------------------- target validation
if (-not $Target -or $Target.Trim().Length -lt 10) { throw "Suspicious target: '$Target'" }
$Target = [System.IO.Path]::GetFullPath($Target)
if ($Target -eq [System.IO.Path]::GetPathRoot($Target)) { throw "Refusing to publish into a drive root: $Target" }
if (Test-Path -LiteralPath $Target -PathType Leaf) { throw "Target is a file, not a directory: $Target" }
$parentName = Split-Path -Leaf (Split-Path -Parent $Target)
if (-not $Force -and $parentName -ne 'skills') {
    throw ("Refusing target '$Target': the parent folder is not 'skills' and this script removes files it does not ship. " +
           "Pass -Target <...\skills\<name>> or add -Force if you really mean it.")
}
$stage = $Target + '.__staging'
if (Test-Path -LiteralPath $stage) { Remove-Item -Recurse -Force -LiteralPath $stage }

Write-Output ("publish: " + $root + " -> " + $Target + $(if ($Force) { ' (forced)' } else { '' }))

# ---------------------------------------------------------------- optional: regression first
if ($Test -and -not $WhatIf) {
    Write-Output "running regression suite (SHT_REQUIRE_BROWSER=1)..."
    $env:SHT_REQUIRE_BROWSER = '1'
    $log = Join-Path $env:TEMP ("sht-tests-" + [guid]::NewGuid().ToString("N") + ".log")
    $prev = $ErrorActionPreference; $ErrorActionPreference = 'Continue'   # unittest writes its summary to stderr; PS 5.1 would turn that into a terminating error
    & python -m unittest discover -s (Join-Path $root 'tests') 2> $log | Out-Null
    $code = $LASTEXITCODE
    $ErrorActionPreference = $prev
    Get-Content -LiteralPath $log -Tail 3 | ForEach-Object { Write-Output ("  " + $_) }
    Remove-Item -LiteralPath $log -Force
    if ($code -ne 0) { throw ("regression suite failed (exit " + $code + "); nothing published") }
}

# ---------------------------------------------------------------- preflight
$missing = @()
foreach ($rel in $includes) { if (-not (Test-Path -LiteralPath (Join-Path $root $rel))) { $missing += $rel } }
if ($missing.Count -gt 0) { throw ("Missing expected file(s):`n  " + ($missing -join "`n  ")) }

# ---------------------------------------------------------------- stage (no target writes yet)
if (-not $WhatIf) {
    New-Item -ItemType Directory -Force -Path $stage | Out-Null
    foreach ($rel in $includes) {
        $dst = Join-Path $stage $rel; $dstDir = Split-Path -Parent $dst
        if (-not (Test-Path -LiteralPath $dstDir)) { New-Item -ItemType Directory -Force -Path $dstDir | Out-Null }
        Copy-Item -LiteralPath (Join-Path $root $rel) -Destination $dst -Force
    }
}

# ---------------------------------------------------------------- stale files in the target
$shipped = $includes | ForEach-Object { $_.ToLowerInvariant() }
$stale = @()
if (Test-Path -LiteralPath $Target) {
    $stale = @(Get-ChildItem -LiteralPath $Target -Recurse -File | ForEach-Object {
        $rel = $_.FullName.Substring($Target.Length).TrimStart('\').ToLowerInvariant()
        if ($shipped -notcontains $rel) { $_ }
    })
}
if ($WhatIf) {
    Write-Output '--- WhatIf: copy list ---'
    foreach ($rel in $includes) { Write-Output ('  copy   ' + $rel) }
    Write-Output '--- WhatIf: stale removals ---'
    if ($stale.Count -eq 0) { Write-Output '  (none)' }
    foreach ($f in $stale) { Write-Output ('  remove ' + $f.FullName.Substring($Target.Length).TrimStart('\')) }
    Write-Output ("would publish " + $includes.Count + " files -> " + $Target)
    exit 0
}
foreach ($f in $stale) { Remove-Item -LiteralPath $f.FullName -Force; Write-Output ('removed stale: ' + $f.FullName.Substring($Target.Length).TrimStart('\')) }

# ---------------------------------------------------------------- swap in the staged package
if (-not (Test-Path -LiteralPath $Target)) { New-Item -ItemType Directory -Force -Path $Target | Out-Null }
foreach ($rel in $includes) {
    $dst = Join-Path $Target $rel; $dstDir = Split-Path -Parent $dst
    if (-not (Test-Path -LiteralPath $dstDir)) { New-Item -ItemType Directory -Force -Path $dstDir | Out-Null }
    Copy-Item -LiteralPath (Join-Path $stage $rel) -Destination $dst -Force
}
Remove-Item -Recurse -Force -LiteralPath $stage
$dirs = Get-ChildItem -LiteralPath $Target -Recurse -Directory | Sort-Object { $_.FullName.Length } -Descending
foreach ($d in $dirs) { if (@(Get-ChildItem -LiteralPath $d.FullName -Force).Count -eq 0) { Remove-Item -LiteralPath $d.FullName -Force } }

$copied = Get-ChildItem -LiteralPath $Target -Recurse -File
$sum = ($copied | Measure-Object Length -Sum).Sum
# ---------------------------------------------------------------- post-check: every shipped file byte-identical to source
$mismatch = @()
foreach ($rel in $includes) {
    $a = (Get-FileHash -Algorithm SHA256 -LiteralPath (Join-Path $root $rel)).Hash
    $b = (Get-FileHash -Algorithm SHA256 -LiteralPath (Join-Path $Target $rel)).Hash
    if ($a -ne $b) { $mismatch += $rel }
}
if ($mismatch.Count -gt 0) { throw ("post-publish hash mismatch:`n  " + ($mismatch -join "`n  ")) }
Write-Output ("published " + $copied.Count + " files, " + [math]::Round($sum / 1KB) + " KB -> " + $Target + " (sha256 verified)")
