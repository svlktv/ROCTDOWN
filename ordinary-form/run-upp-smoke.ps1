param([string]$Report = (Join-Path $PWD ("ROCTDOWN-smoke-" + (Get-Date -Format yyyyMMdd-HHmmss) + ".json")))
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$venv = Join-Path $env:LOCALAPPDATA 'ROCTDOWN\python-smoke'
$python = Join-Path $venv 'Scripts\python.exe'
if (!(Test-Path $python)) {
    & py -3.12 -m venv $venv
    if ($LASTEXITCODE -ne 0) { throw 'Python 3.12 is required to prepare the local test.' }
}
& $python -m pip install -r (Join-Path $PSScriptRoot 'requirements-smoke.txt')
if ($LASTEXITCODE -ne 0) { throw 'Unable to install local test dependencies.' }
& $python (Join-Path $PSScriptRoot 'smoke_platform.py') --upp-test-copy --epf (Join-Path $root 'build\MCP_Toolkit_Ordinary.epf') --report $Report
exit $LASTEXITCODE
