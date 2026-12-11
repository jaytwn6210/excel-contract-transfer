param()

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = Join-Path $root '.venv\Scripts\python.exe'
$vpk = Join-Path $root '.tools\vpk\vpk.exe'
$dotnet = Join-Path $root '.tools\dotnet'

if (-not (Test-Path -LiteralPath $python)) { throw 'Missing .venv. Create it with python -m venv .venv and install desktop/requirements-build.txt.' }
if (-not (Test-Path -LiteralPath $vpk)) { throw 'Missing vpk 1.2.161 in .tools/vpk.' }

$version = (& $python -c "import sys; sys.path.insert(0, r'$root\desktop'); from desktop_app import VERSION; print(VERSION)").Trim()
if ($LASTEXITCODE -ne 0 -or -not $version) { throw 'Could not read app version.' }

& $python -m PyInstaller --noconfirm --clean --onedir --windowed --name ExcelContractTransfer --paths (Join-Path $root 'desktop') --distpath (Join-Path $root 'dist') --workpath (Join-Path $root 'build') --specpath (Join-Path $root 'build') --hidden-import pythoncom --hidden-import pywintypes (Join-Path $root 'desktop\desktop_app.py')
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller build failed.' }

if (Test-Path -LiteralPath (Join-Path $dotnet 'dotnet.exe')) {
    $env:DOTNET_ROOT = $dotnet
    $env:PATH = "$dotnet;$env:PATH"
} else {
    $installedDotnet = Get-Command dotnet -ErrorAction Stop
    $env:DOTNET_ROOT = Split-Path -Parent $installedDotnet.Source
}
& $vpk pack --packId JayTwn.ExcelContractTransfer --packVersion $version --packDir (Join-Path $root 'dist\ExcelContractTransfer') --mainExe ExcelContractTransfer.exe --packTitle '案件資料批次轉填' --packAuthors 'JayTwn' --outputDir (Join-Path $root 'Releases') --runtime win-x64 --noPortable --msi --instLocation Either --instReadme (Join-Path $root 'installer\readme.md') --yes
if ($LASTEXITCODE -ne 0) { throw 'Velopack installer build failed.' }

Write-Output "Built desktop installer version $version in $(Join-Path $root 'Releases')"
