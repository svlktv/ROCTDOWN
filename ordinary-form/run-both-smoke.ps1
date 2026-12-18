param([string]$Report = (Join-Path $PWD ("ROCTDOWN-both-" + (Get-Date -Format yyyyMMdd-HHmmss) + ".json")))
$ErrorActionPreference = 'Stop'
if (![Environment]::Is64BitOperatingSystem) { throw 'Windows x64 and a 64-bit 1C thick client are required.' }
$root = Split-Path $PSScriptRoot -Parent
$artifact = 'ROCTDOWN_Ordinary_BothModes_Test_x64.epf'
$epf = Join-Path (Join-Path $root 'build') $artifact
$hashLine = @(Get-Content (Join-Path $PSScriptRoot 'SHA256SUMS') | Where-Object { $_ -like "*/$artifact" })
if ($hashLine.Count -ne 1 -or $hashLine[0] -notmatch '^[0-9a-f]{64}  build/') { throw 'EPF manifest is invalid.' }
$expected = $hashLine[0].Substring(0,64)
if ((Get-FileHash $epf -Algorithm SHA256).Hash -ne $expected) { throw 'EPF does not match the candidate manifest. Re-download the same archive.' }
$venv = Join-Path $env:LOCALAPPDATA 'ROCTDOWN\python-smoke'
$python = Join-Path $venv 'Scripts\python.exe'
if (!(Test-Path $python)) {
    & py -3.12 -m venv $venv
    if ($LASTEXITCODE -ne 0) { throw 'Python 3.12 is required to prepare the local test.' }
}
& $python -m pip install -r (Join-Path $PSScriptRoot 'requirements-smoke.txt')
if ($LASTEXITCODE -ne 0) { throw 'Unable to install local test dependencies.' }
& $python (Join-Path $PSScriptRoot 'smoke_both.py') --epf $epf --report $Report
exit $LASTEXITCODE
