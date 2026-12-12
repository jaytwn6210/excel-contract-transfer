param()

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = Join-Path $root '.venv\Scripts\python.exe'
$vpk = Join-Path $root '.tools\vpk\vpk.exe'
$dotnet = Join-Path $root '.tools\dotnet'
$ui = Join-Path $root 'ui'
$icon = Join-Path $root 'installer\Excel_Data_Extractor_Color.ico'

if (-not (Test-Path -LiteralPath $python)) { throw 'Missing .venv. Create it with python -m venv .venv and install desktop/requirements-build.txt.' }
if (-not (Test-Path -LiteralPath $vpk)) { throw 'Missing vpk 1.2.161 in .tools/vpk.' }
if (-not (Test-Path -LiteralPath $icon)) { throw 'Missing installer icon.' }

$env:VITE_APP_VERSION = [regex]::Match((Get-Content -Raw -LiteralPath (Join-Path $root 'desktop\modern_app.py')), 'VERSION = "([0-9]+\.[0-9]+\.[0-9]+)"').Groups[1].Value
if (-not $env:VITE_APP_VERSION) { throw 'Could not read app version.' }
Push-Location $ui
try {
    & npm ci
    if ($LASTEXITCODE -ne 0) { throw 'npm ci failed.' }
    & npm run build
    if ($LASTEXITCODE -ne 0) { throw 'UI build failed.' }
} finally { Pop-Location }

$version = (& $python -c "import sys; sys.path.insert(0, r'$root\desktop'); from modern_app import VERSION; print(VERSION)").Trim()
if ($LASTEXITCODE -ne 0 -or -not $version) { throw 'Could not read app version.' }
$releaseDir = Join-Path $root "Releases\v$version"

& $python -m PyInstaller --noconfirm --clean --onedir --windowed --name ExcelContractTransfer --icon $icon --paths (Join-Path $root 'desktop') --distpath (Join-Path $root 'dist') --workpath (Join-Path $root 'build') --specpath (Join-Path $root 'build') --add-data "$(Join-Path $ui 'dist');ui/dist" --collect-all webview --hidden-import pythoncom --hidden-import pywintypes --hidden-import win32timezone (Join-Path $root 'desktop\modern_app.py')
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller build failed.' }

if (Test-Path -LiteralPath (Join-Path $dotnet 'dotnet.exe')) {
    $env:DOTNET_ROOT = $dotnet
    $env:PATH = "$dotnet;$env:PATH"
} else {
    $installedDotnet = Get-Command dotnet -ErrorAction Stop
    $env:DOTNET_ROOT = Split-Path -Parent $installedDotnet.Source
}
& $vpk pack --packId JayTwn.ExcelContractTransfer --packVersion $version --packDir (Join-Path $root 'dist\ExcelContractTransfer') --mainExe ExcelContractTransfer.exe --icon $icon --packTitle 'Excel Contract Transfer' --packAuthors 'JayTwn' --outputDir $releaseDir --runtime win-x64 --noPortable --msi --instLocation Either --instReadme (Join-Path $root 'installer\readme.md') --yes
if ($LASTEXITCODE -ne 0) { throw 'Velopack installer build failed.' }

& $python (Join-Path $root 'scripts\verify_release.py') $version
if ($LASTEXITCODE -ne 0) { throw 'Release verification failed; older folders were retained.' }
& (Join-Path $root 'scripts\prune_local_releases.ps1') -CurrentVersion $version -Apply

Write-Output "Built desktop installer version $version in $releaseDir"
