param(
    [Parameter(Mandatory = $true)]
    [string]$CurrentVersion,
    [switch]$Apply
)

$ErrorActionPreference = 'Stop'
if ($CurrentVersion -notmatch '^\d+\.\d+\.\d+$') { throw 'Invalid current version.' }

$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path.TrimEnd('\')
$releaseRoot = (Resolve-Path -LiteralPath (Join-Path $projectRoot 'Releases')).Path.TrimEnd('\')
$expectedRoot = [System.IO.Path]::GetFullPath((Join-Path $projectRoot 'Releases')).TrimEnd('\')
if (-not [string]::Equals($releaseRoot, $expectedRoot, [StringComparison]::OrdinalIgnoreCase) -or
    -not $releaseRoot.StartsWith($projectRoot + '\', [StringComparison]::OrdinalIgnoreCase)) {
    throw 'Release output path is outside the project.'
}

$versionFolders = @(Get-ChildItem -LiteralPath $releaseRoot -Force -Directory |
    Where-Object { $_.Name -match '^v\d+\.\d+\.\d+$' } |
    Sort-Object { [version]($_.Name.Substring(1)) } -Descending)
if ($versionFolders.Count -eq 0 -or $versionFolders[0].Name -ne "v$CurrentVersion") {
    throw 'The newly built version is not the latest local release.'
}
$keep = @($versionFolders | Select-Object -First 2)
$older = @($versionFolders | Select-Object -Skip 2)
$keepNames = @($keep | ForEach-Object Name)
Write-Output "Keep local release folders: $($keepNames -join ', ')"
Write-Output "Older local release folders: $(@($older | ForEach-Object Name) -join ', ')"

$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
$verify = Join-Path $projectRoot 'scripts\verify_release.py'
if (-not (Test-Path -LiteralPath $python)) { throw 'Build Python environment is missing.' }
foreach ($folder in $keep) {
    & $python $verify $folder.Name.Substring(1)
    if ($LASTEXITCODE -ne 0) { throw "Could not verify $($folder.Name); cleanup stopped." }
}

$latestFeed = Get-Content -Raw -LiteralPath (Join-Path $versionFolders[0].FullName 'releases.win.json') | ConvertFrom-Json
$referencedVersions = @($latestFeed.Assets | ForEach-Object { "v$($_.Version)" })
foreach ($folder in $older) {
    if ($referencedVersions -contains $folder.Name) { throw "Latest update feed still references $($folder.Name)." }
    $expectedFolder = [System.IO.Path]::GetFullPath((Join-Path $releaseRoot $folder.Name)).TrimEnd('\')
    $resolvedFolder = (Resolve-Path -LiteralPath $folder.FullName).Path.TrimEnd('\')
    if (-not [string]::Equals($resolvedFolder, $expectedFolder, [StringComparison]::OrdinalIgnoreCase) -or
        -not $resolvedFolder.StartsWith($releaseRoot + '\', [StringComparison]::OrdinalIgnoreCase) -or
        ($folder.Attributes -band [System.IO.FileAttributes]::ReparsePoint)) {
        throw "Unsafe release folder path: $($folder.FullName)"
    }
    $number = $folder.Name.Substring(1)
    $allowed = @(
        'assets.win.json', 'RELEASES', 'release-notes.md', 'releases.win.json',
        'JayTwn.ExcelContractTransfer-win-Setup.exe',
        'JayTwn.ExcelContractTransfer-win.msi',
        "JayTwn.ExcelContractTransfer-$number-full.nupkg",
        "JayTwn.ExcelContractTransfer-$number-delta.nupkg"
    )
    $unknown = @(Get-ChildItem -LiteralPath $resolvedFolder -Force | Where-Object {
        $_.PSIsContainer -or $_.Name -notin $allowed -or
        ($_.Attributes -band [System.IO.FileAttributes]::ReparsePoint)
    })
    if ($unknown.Count -ne 0) {
        throw "Unrecognized content in $($folder.Name): $(@($unknown | ForEach-Object Name) -join ', '). Cleanup stopped."
    }
}

if (-not $Apply) { Write-Output 'Dry run only; no folder was deleted.'; return }
foreach ($folder in $older) {
    $resolvedFolder = (Resolve-Path -LiteralPath $folder.FullName).Path.TrimEnd('\')
    $expectedFolder = [System.IO.Path]::GetFullPath((Join-Path $releaseRoot $folder.Name)).TrimEnd('\')
    if (-not [string]::Equals($resolvedFolder, $expectedFolder, [StringComparison]::OrdinalIgnoreCase) -or
        -not $resolvedFolder.StartsWith($releaseRoot + '\', [StringComparison]::OrdinalIgnoreCase) -or
        ((Get-Item -LiteralPath $resolvedFolder).Attributes -band [System.IO.FileAttributes]::ReparsePoint)) {
        throw "Release folder path changed before deletion: $($folder.FullName)"
    }
    Remove-Item -LiteralPath $resolvedFolder -Recurse -Force
    Write-Output "Removed local release folder $($folder.Name)."
}

$remaining = @(Get-ChildItem -LiteralPath $releaseRoot -Force -Directory |
    Where-Object { $_.Name -match '^v\d+\.\d+\.\d+$' } |
    Sort-Object { [version]($_.Name.Substring(1)) } -Descending)
if ($remaining.Count -ne $keep.Count -or @($remaining | ForEach-Object Name | Where-Object { $_ -notin $keepNames }).Count -ne 0) {
    throw 'Local release folder cleanup did not leave exactly the expected versions.'
}
Write-Output "Verified retained local release folders: $($keepNames -join ', ')"
