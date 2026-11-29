param([Parameter(Mandatory)][string]$Tag)
$ErrorActionPreference = 'Stop'
if ($Tag -cnotmatch '^v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$') { throw 'Use a stable vMAJOR.MINOR.PATCH tag' }
Set-Location (Split-Path $PSScriptRoot)
$dist = Join-Path $PWD 'dist'
$payload = Join-Path $dist 'payload'
if (Test-Path $payload) { throw 'Build requires a clean dist/payload folder' }
New-Item -Type Directory -Path $payload -Force | Out-Null

# A self-contained CPython distribution; installs and updates run offline once downloaded.
nuget install python -Version 3.13.9 -Source https://api.nuget.org/v3/index.json -OutputDirectory $dist -ExcludeVersion -NonInteractive
if ($LASTEXITCODE) { throw 'Python runtime download failed' }
Copy-Item "$dist/python/tools" "$payload/runtime" -Recurse
$python = Join-Path $payload 'runtime/python.exe'
& $python -m pip install --disable-pip-version-check --only-binary=:all: --no-compile --target "$payload/runtime/Lib/site-packages" -r backend/requirements.txt
if ($LASTEXITCODE) { throw 'Python dependency installation failed' }

# Package tracked application code, the freshly built frontend, and demo fixtures.
foreach ($file in (git ls-files backend)) {
    if ($file -match '^backend/(static/|data/|venv/|\.env$)') { continue }
    $to = Join-Path $payload $file
    New-Item -ItemType Directory -Force -Path (Split-Path $to) | Out-Null
    Copy-Item -LiteralPath $file -Destination $to
}
Copy-Item backend/static "$payload/backend/static" -Recurse
[IO.File]::WriteAllText("$payload/VERSION", $Tag)
& $python -m zipfile -c "$dist/EquityLens-Windows-x64.zip" "$payload/VERSION" "$payload/backend" "$payload/runtime"
if ($LASTEXITCODE) { throw 'ZIP creation failed' }
$iscc = Join-Path ([Environment]::GetFolderPath('ProgramFilesX86')) 'Inno Setup 6/ISCC.exe'
& $iscc "/DReleaseTag=$Tag" windows/setup.iss
if ($LASTEXITCODE) { throw 'Installer compilation failed' }
