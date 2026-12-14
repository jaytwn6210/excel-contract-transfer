param()

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = Join-Path $root '.venv\Scripts\python.exe'
$vpk = Join-Path $root '.tools\vpk\vpk.exe'
$dotnet = Join-Path $root '.tools\dotnet'
$ui = Join-Path $root 'dashboard-ui'
$icon = Join-Path $root 'installer\ExcelContractTransferDashboard_QR.ico'
$app = Join-Path $root 'dashboard\dashboard_app.py'

if (-not (Test-Path -LiteralPath $python)) { throw 'Missing project .venv.' }
if (-not (Test-Path -LiteralPath $vpk)) { throw 'Missing project vpk.' }
if (-not (Test-Path -LiteralPath $icon)) { throw 'Missing installer icon.' }
& $python -c 'import rapidocr, onnxruntime, pillow_heif, qrcode'
if ($LASTEXITCODE -ne 0) { throw 'Missing dashboard OCR dependencies. Install dashboard/requirements-ocr.txt.' }

$version = [regex]::Match((Get-Content -Raw -LiteralPath $app), 'VERSION = "([0-9]+\.[0-9]+\.[0-9]+)"').Groups[1].Value
if (-not $version) { throw 'Could not read dashboard version.' }
$env:VITE_APP_VERSION = $version
Push-Location $ui
try {
    & npm ci
    if ($LASTEXITCODE -ne 0) { throw 'Dashboard npm ci failed.' }
    & npm run lint
    if ($LASTEXITCODE -ne 0) { throw 'Dashboard UI lint failed.' }
    & npm run build
    if ($LASTEXITCODE -ne 0) { throw 'Dashboard UI build failed.' }
} finally { Pop-Location }

$buildDir = Join-Path $root 'build\dashboard'
$distDir = Join-Path $root 'dist\dashboard'
$releaseDir = Join-Path $root "Releases\dashboard\v$version"
$versionFile = Join-Path $buildDir 'version_info.txt'
& $python (Join-Path $root 'dashboard\write_version.py') $version '案件資料批次轉填－深色儀表板' 'ExcelContractTransferDashboard.exe' $versionFile
if ($LASTEXITCODE -ne 0) { throw 'Dashboard version resource failed.' }

& $python -m PyInstaller --version-file $versionFile --noconfirm --clean --onedir --windowed --name ExcelContractTransferDashboard --icon $icon --paths (Join-Path $root 'desktop') --paths (Join-Path $root 'dashboard') --distpath $distDir --workpath $buildDir --specpath $buildDir --add-data "$(Join-Path $ui 'dist');dashboard-ui/dist" --collect-all webview --collect-all rapidocr --collect-all onnxruntime --collect-all pillow_heif --hidden-import pythoncom --hidden-import pywintypes --hidden-import win32timezone $app
if ($LASTEXITCODE -ne 0) { throw 'Dashboard PyInstaller build failed.' }

& (Join-Path $distDir 'ExcelContractTransferDashboard\ExcelContractTransferDashboard.exe') --selftest
if ($LASTEXITCODE -ne 0) { throw 'Dashboard EXE selftest failed.' }

if (Test-Path -LiteralPath (Join-Path $dotnet 'dotnet.exe')) {
    $env:DOTNET_ROOT = $dotnet
    $env:PATH = "$dotnet;$env:PATH"
} else {
    $installedDotnet = Get-Command dotnet -ErrorAction Stop
    $env:DOTNET_ROOT = Split-Path -Parent $installedDotnet.Source
}
& $vpk pack --packId JayTwn.ExcelContractTransferDashboard --packVersion $version --packDir (Join-Path $distDir 'ExcelContractTransferDashboard') --mainExe ExcelContractTransferDashboard.exe --icon $icon --packTitle 'Excel Contract Transfer Dashboard' --packAuthors 'JayTwn' --outputDir $releaseDir --channel dashboard-win --runtime win-x64 --noPortable --msi --instLocation Either --instReadme (Join-Path $root 'installer\dashboard-readme.md') --yes
if ($LASTEXITCODE -ne 0) { throw 'Dashboard installer build failed.' }

$msiFiles = @(Get-ChildItem -LiteralPath $releaseDir -Filter '*.msi' -File)
$setupFiles = @(Get-ChildItem -LiteralPath $releaseDir -Filter '*Setup.exe' -File)
if ($msiFiles.Count -ne 1 -or $setupFiles.Count -ne 1) { throw 'Expected one dashboard MSI and one generated Setup.exe.' }
$releaseFullPath = [IO.Path]::GetFullPath($releaseDir).TrimEnd('\')
foreach ($file in @($msiFiles[0], $setupFiles[0])) {
    if ([IO.Path]::GetFullPath($file.DirectoryName).TrimEnd('\') -ne $releaseFullPath) { throw 'Installer path escaped release directory.' }
}
$namedMsi = Join-Path $releaseDir 'ExcelContractTransfer-QR code-win.msi'
Move-Item -LiteralPath $msiFiles[0].FullName -Destination $namedMsi -Force
Remove-Item -LiteralPath $setupFiles[0].FullName

& $python (Join-Path $root 'scripts\verify_dashboard_release.py') $version
if ($LASTEXITCODE -ne 0) { throw 'Dashboard release verification failed.' }
& (Join-Path $root 'scripts\prune_dashboard_releases.ps1') -CurrentVersion $version -Apply
if ($LASTEXITCODE -ne 0) { throw 'Dashboard release cleanup failed.' }
Write-Output "Built local dashboard installer version $version in $releaseDir"
