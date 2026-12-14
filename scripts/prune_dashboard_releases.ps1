param(
    [Parameter(Mandatory = $true)]
    [string]$CurrentVersion,
    [switch]$Apply
)

$ErrorActionPreference = 'Stop'
if ($CurrentVersion -notmatch '^\d+\.\d+\.\d+$') { throw 'Invalid dashboard version.' }

$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path.TrimEnd('\')
$releaseRoot = (Resolve-Path -LiteralPath (Join-Path $projectRoot 'Releases\dashboard')).Path.TrimEnd('\')
$expectedRoot = [IO.Path]::GetFullPath((Join-Path $projectRoot 'Releases\dashboard')).TrimEnd('\')
if (-not [string]::Equals($releaseRoot, $expectedRoot, [StringComparison]::OrdinalIgnoreCase) -or
    -not $releaseRoot.StartsWith($projectRoot + '\', [StringComparison]::OrdinalIgnoreCase)) {
    throw 'Dashboard release path is outside the project.'
}

$allFolders = @(Get-ChildItem -LiteralPath $releaseRoot -Force -Directory)
$unexpected = @($allFolders | Where-Object { $_.Name -notmatch '^v\d+\.\d+\.\d+$' -or
    ($_.Attributes -band [IO.FileAttributes]::ReparsePoint) })
if ($unexpected.Count) { throw "Unexpected dashboard release folders: $(@($unexpected | ForEach-Object Name) -join ', ')" }
$folders = @($allFolders | Sort-Object { [version]($_.Name.Substring(1)) } -Descending)
if (-not $folders.Count -or $folders[0].Name -ne "v$CurrentVersion") {
    throw 'The newly built dashboard version is not the latest local release.'
}
$keep = @($folders | Select-Object -First 2)
$older = @($folders | Select-Object -Skip 2)
$keepNames = @($keep | ForEach-Object Name)
Write-Output "Keep dashboard release folders: $($keepNames -join ', ')"
Write-Output "Older dashboard release folders: $(@($older | ForEach-Object Name) -join ', ')"

$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Project Python environment is missing.' }
& $python (Join-Path $projectRoot 'scripts\verify_dashboard_release.py') $CurrentVersion
if ($LASTEXITCODE -ne 0) { throw 'Latest dashboard release validation failed; cleanup stopped.' }
$feed = Get-Content -Raw -LiteralPath (Join-Path $folders[0].FullName 'releases.dashboard-win.json') | ConvertFrom-Json
$referenced = @($feed.Assets | ForEach-Object { "v$($_.Version)" })

foreach ($folder in $older) {
    $expected = [IO.Path]::GetFullPath((Join-Path $releaseRoot $folder.Name)).TrimEnd('\')
    $resolved = (Resolve-Path -LiteralPath $folder.FullName).Path.TrimEnd('\')
    if (-not [string]::Equals($resolved, $expected, [StringComparison]::OrdinalIgnoreCase) -or
        -not $resolved.StartsWith($releaseRoot + '\', [StringComparison]::OrdinalIgnoreCase) -or
        ($folder.Attributes -band [IO.FileAttributes]::ReparsePoint) -or
        ($referenced -contains $folder.Name)) {
        throw "Unsafe or referenced dashboard release folder: $($folder.FullName)"
    }
    $number = $folder.Name.Substring(1)
    $allowed = @(
        'assets.win.json', 'assets.dashboard-win.json', 'RELEASES', 'RELEASES-dashboard-win',
        'release-notes.md', 'releases.win.json', 'releases.dashboard-win.json',
        'ExcelContractTransfer-QR Code-win-Setup.exe', 'ExcelContractTransfer-QR code-win.msi',
        'JayTwn.ExcelContractTransferDashboard-win-Setup.exe',
        'JayTwn.ExcelContractTransferDashboard-dashboard-win-Setup.exe',
        'JayTwn.ExcelContractTransferDashboard-win.msi',
        'JayTwn.ExcelContractTransferDashboard-dashboard-win.msi',
        "JayTwn.ExcelContractTransferDashboard-$number-full.nupkg",
        "JayTwn.ExcelContractTransferDashboard-$number-delta.nupkg",
        "JayTwn.ExcelContractTransferDashboard-$number-dashboard-win-full.nupkg",
        "JayTwn.ExcelContractTransferDashboard-$number-dashboard-win-delta.nupkg"
    )
    $unknown = @(Get-ChildItem -LiteralPath $resolved -Force | Where-Object {
        $_.PSIsContainer -or $_.Name -notin $allowed -or
        ($_.Attributes -band [IO.FileAttributes]::ReparsePoint)
    })
    if ($unknown.Count) {
        throw "Unrecognized content in $($folder.Name): $(@($unknown | ForEach-Object Name) -join ', '). Cleanup stopped."
    }
}

if (-not $Apply) { Write-Output 'Dry run only; no folder was deleted.'; return }
foreach ($folder in $older) {
    $expected = [IO.Path]::GetFullPath((Join-Path $releaseRoot $folder.Name)).TrimEnd('\')
    $resolved = (Resolve-Path -LiteralPath $folder.FullName).Path.TrimEnd('\')
    if (-not [string]::Equals($resolved, $expected, [StringComparison]::OrdinalIgnoreCase) -or
        -not $resolved.StartsWith($releaseRoot + '\', [StringComparison]::OrdinalIgnoreCase) -or
        ((Get-Item -LiteralPath $resolved).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "Dashboard release folder changed before deletion: $($folder.FullName)"
    }
    Remove-Item -LiteralPath $resolved -Recurse -Force
    Write-Output "Removed local dashboard release folder $($folder.Name)."
}
$remaining = @(Get-ChildItem -LiteralPath $releaseRoot -Force -Directory | Sort-Object { [version]($_.Name.Substring(1)) } -Descending)
if ($remaining.Count -ne $keep.Count -or @($remaining | ForEach-Object Name | Where-Object { $_ -notin $keepNames }).Count) {
    throw 'Dashboard release cleanup did not leave the expected versions.'
}
Write-Output "Verified retained dashboard release folders: $($keepNames -join ', ')"
