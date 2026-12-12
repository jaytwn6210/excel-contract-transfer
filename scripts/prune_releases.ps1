param(
    [switch]$Apply,
    [switch]$OlderUpgradeVerified
)

$ErrorActionPreference = 'Stop'
$repo = 'jaytwn6210/excel-contract-transfer'
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path.TrimEnd('\')
$releaseRoot = (Resolve-Path -LiteralPath (Join-Path $root 'Releases')).Path.TrimEnd('\')
$releaseJson = gh api "repos/$repo/releases?per_page=100"
if ($LASTEXITCODE -ne 0) { throw 'Could not list GitHub Releases.' }
$all = @()
foreach ($item in (ConvertFrom-Json -InputObject ($releaseJson -join "`n"))) { $all += $item }
Write-Output "Release records: $($all.Count)"

$stable = @($all | Where-Object {
    -not $_.draft -and -not $_.prerelease -and $_.tag_name -match '^v\d+\.\d+\.\d+$' -and
    (@($_.assets | Where-Object name -like 'JayTwn.ExcelContractTransfer-*-full.nupkg').Count -eq 1)
} | Sort-Object { [version]($_.tag_name.Substring(1)) } -Descending)
Write-Output "Matching stable releases: $($stable.Count)"
if ($stable.Count -lt 2) { throw 'Need at least two published stable versions before pruning.' }
$keep = @($stable | Select-Object -First 2)
$older = @($stable | Select-Object -Skip 2)
Write-Output "Keep: $($keep.tag_name -join ', ')"
Write-Output "Older stable releases: $($older.tag_name -join ', ')"
if ($older.Count -eq 0) { return }

$latest = $keep[0].tag_name
$feedUrl = "https://github.com/$repo/releases/download/$latest/releases.win.json"
$response = Invoke-WebRequest -Uri $feedUrl -UseBasicParsing
$feedText = if ($response.Content -is [byte[]]) { [Text.Encoding]::UTF8.GetString($response.Content) } else { [string]$response.Content }
$feed = $feedText | ConvertFrom-Json
$referenced = @($feed.Assets | ForEach-Object Version)
if ($referenced -contains $null -or $referenced -notcontains $latest.Substring(1)) { throw 'Latest feed is invalid.' }

$allowedName = '^(assets\.win\.json|RELEASES|release-notes\.md|releases\.win\.json|JayTwn\.ExcelContractTransfer-\d+\.\d+\.\d+-(full|delta)\.nupkg|JayTwn\.ExcelContractTransfer-win(-Setup\.exe|\.msi))$'
foreach ($release in $older) {
    $tag = [string]$release.tag_name
    if ($referenced -contains $tag.Substring(1)) { throw "Latest feed still references $tag." }
    $required = @(
        'JayTwn.ExcelContractTransfer-win-Setup.exe',
        "JayTwn.ExcelContractTransfer-$($tag.Substring(1))-full.nupkg",
        'releases.win.json'
    )
    $assetNames = @($release.assets | ForEach-Object name)
    foreach ($name in $required) {
        if ($assetNames -notcontains $name) { throw "$tag is missing required asset $name." }
    }
    $local = Join-Path $releaseRoot $tag
    if (Test-Path -LiteralPath $local) {
        $resolved = (Resolve-Path -LiteralPath $local).Path
        if ($resolved -ne (Join-Path $releaseRoot $tag) -or -not $resolved.StartsWith($releaseRoot + '\', [StringComparison]::OrdinalIgnoreCase)) {
            throw "Local path escaped Releases: $resolved"
        }
        $unknown = @(Get-ChildItem -LiteralPath $resolved -Force | Where-Object { $_.PSIsContainer -or $_.Name -notmatch $allowedName })
        if ($unknown.Count) { throw "Unrecognized local files in $tag; leaving it untouched: $($unknown.Name -join ', ')" }
    }
}

if (-not $Apply) { Write-Output 'Dry run only. No releases, tags, or local files were deleted.'; return }
if (-not $OlderUpgradeVerified) { throw 'Verify an isolated older installation can update to the latest version, then pass -OlderUpgradeVerified.' }

foreach ($release in $older) {
    $tag = [string]$release.tag_name
    gh release delete $tag --repo $repo --cleanup-tag --yes
    if ($LASTEXITCODE -ne 0) { throw "Could not delete GitHub Release $tag; stopped." }
    $local = Join-Path $releaseRoot $tag
    if (Test-Path -LiteralPath $local) {
        $resolved = (Resolve-Path -LiteralPath $local).Path
        if ($resolved -ne (Join-Path $releaseRoot $tag) -or -not $resolved.StartsWith($releaseRoot + '\', [StringComparison]::OrdinalIgnoreCase)) {
            throw "Local path changed before deletion: $resolved"
        }
        Remove-Item -LiteralPath $resolved -Recurse -Force
    }
    Write-Output "Removed older stable release $tag."
}

$releaseJson = gh api "repos/$repo/releases?per_page=100"
if ($LASTEXITCODE -ne 0) { throw 'Could not re-list GitHub Releases.' }
$remaining = @()
foreach ($item in (ConvertFrom-Json -InputObject ($releaseJson -join "`n"))) {
    if (-not $item.draft -and -not $item.prerelease -and $item.tag_name -match '^v\d+\.\d+\.\d+$') { $remaining += $item }
}
if ($remaining.Count -ne 2) { throw 'Stable release count after pruning is not two.' }
Write-Output "Verified two stable releases remain: $($remaining.tag_name -join ', ')"
