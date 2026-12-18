param(
    [Parameter(Mandatory)][string]$OpenSslArchive,
    [Parameter(Mandatory)][string]$HttpLibHeader,
    [Parameter(Mandatory)][string]$WorkDir,
    [switch]$NoAsm
)
$ErrorActionPreference = 'Stop'
if (-not $IsWindows -or [IntPtr]::Size -ne 8) { throw 'Requires Windows x64 PowerShell 7.' }
$native = (Resolve-Path "$PSScriptRoot/..").Path
$sslAsset = (Resolve-Path $OpenSslArchive).Path
$header = (Resolve-Path $HttpLibHeader).Path
$root = [IO.Path]::GetFullPath($WorkDir)
function RequireHash($Path,$Hash) {
    if ((Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash -ine $Hash) { throw "SHA-256 mismatch: $Path" }
}
RequireHash $sslAsset '809c73022dfbda5dc7c6c6908cb838d59cbbace61c02f4e6b5cbf0b3c456ca03'
RequireHash $header 'f80415b523826eba32ce12cbcea998e90b0af70074216335baa1b61c677e5ed6'
if (Test-Path -LiteralPath $root) { throw "Use a fresh scratch directory: $root" }
# Fail closed on CMD metacharacters and narrow OpenSSL path limitations.
foreach ($p in @($native,$sslAsset,$header,$root)) {
    if ($p -notmatch '^[A-Za-z]:[\\A-Za-z0-9._ -]+$') { throw "Non-local or unsupported build path: $p" }
}
$null = New-Item -ItemType Directory -Path $root
$perl = (Get-Command perl.exe -ErrorAction Stop).Source
$cmake = (Get-Command cmake.exe -ErrorAction Stop).Source
$vswhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
$vs = & $vswhere -version '[17.0,18.0)' -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if ($LASTEXITCODE -ne 0 -or -not $vs) { throw 'Install Visual Studio 2022 Desktop C++ x64.' }
$vscmd = Join-Path $vs 'Common7\Tools\VsDevCmd.bat'
$asmFlag = ''
if ($NoAsm) { $asmFlag = 'no-asm' } else { & nasm.exe -v; if ($LASTEXITCODE -ne 0) { throw 'NASM is required.' } }
& $perl -v
if ($LASTEXITCODE -ne 0) { throw 'Perl failed.' }
& $cmake --version
if ($LASTEXITCODE -ne 0) { throw 'CMake failed.' }
& tar.exe -xf $sslAsset -C $root
if ($LASTEXITCODE -ne 0) { throw 'OpenSSL extraction failed.' }
$src = Join-Path $root 'openssl-3.5.10'
$prefix = Join-Path $root 'openssl-static'
$out = Join-Path $root 'native'
$vc = Join-Path $root 'build.cmd'
$loader = Join-Path $native 'tests/native_tls_windows_loader.cpp'
@"
@echo off
setlocal
call "$vscmd" -no_logo -arch=amd64 -host_arch=amd64 || exit /b 1
where cl.exe || exit /b 1
where nmake.exe || exit /b 1
cd /d "$src" || exit /b 1
"$perl" Configure VC-WIN64A no-shared no-pinshared no-atexit no-autoload-config no-dso no-module no-engine no-legacy no-tests no-docs no-comp no-quic no-apps no-makedepend $asmFlag --prefix="$prefix" || exit /b 1
nmake /nologo build_libs || exit /b 1
nmake /nologo install_dev || exit /b 1
cd /d "$root" || exit /b 1
"$cmake" -S "$native" -B "$out" -G "Visual Studio 17 2022" -A x64 -DCMAKE_CXX_FLAGS="/D_WIN32_WINNT=0x0A00 /EHsc" -DMCPHTTPTRANSPORT_NATIVE_TLS=ON -DMCPHTTPTRANSPORT_TLS_HTTPLIB_HEADER="$header" -DOPENSSL_ROOT_DIR="$prefix" || exit /b 1
"$cmake" --build "$out" --config Release --parallel 3 || exit /b 1
cl.exe /nologo /std:c++17 /MT /EHsc /O2 /utf-8 /W3 /D_WINDOWS /DWIN32_LEAN_AND_MEAN /DNOMINMAX /I"$root" /I"$native\include" /I"$native\src" "$loader" /Fe:"$out\Release\roctdown_tls_windows_loader.exe" || exit /b 1
dumpbin.exe /headers "$out\Release\MCPHttpTransport.dll" > "$root\headers.txt" || exit /b 1
dumpbin.exe /exports "$out\Release\MCPHttpTransport.dll" > "$root\exports.txt" || exit /b 1
dumpbin.exe /dependents "$out\Release\MCPHttpTransport.dll" > "$root\imports.txt" || exit /b 1
"@ | Set-Content -LiteralPath $vc -Encoding ascii
& $env:ComSpec /d /c ('call "' + $vc + '"')
if ($LASTEXITCODE -ne 0) { throw 'MSVC or OpenSSL build failed.' }
$generated = Get-Content -Raw (Join-Path $prefix 'include/openssl/configuration.h')
if ($generated -notmatch '#\s+define OPENSSL_NO_AUTOLOAD_CONFIG' -or $generated -notmatch '#\s+define OPENSSL_NO_DSO') { throw 'Unexpected OpenSSL config.' }
$cfg = Get-Content -Raw (Join-Path $src 'configdata.pm')
if ($cfg -notmatch '"no-module"') { throw 'OpenSSL module disabling not verified.' }
# Verify actual binary fields; dumpbin human-readable flags differ between versions.
$dll = Join-Path $out 'Release/MCPHttpTransport.dll'
$pe = [IO.File]::ReadAllBytes($dll)
if ($pe.Length -lt 256 -or [BitConverter]::ToUInt16($pe,0) -ne 0x5A4D) { throw 'Missing DOS PE header.' }
$offset = [BitConverter]::ToInt32($pe,0x3C)
if ($offset -lt 64 -or $offset -gt ($pe.Length - 26) -or
    [BitConverter]::ToUInt32($pe,$offset) -ne 0x00004550 -or
    [BitConverter]::ToUInt16($pe,$offset + 4) -ne 0x8664 -or
    ([BitConverter]::ToUInt16($pe,$offset + 22) -band 0x2000) -eq 0 -or
    [BitConverter]::ToUInt16($pe,$offset + 24) -ne 0x20B) { throw 'Invalid PE32+ x64 DLL header.' }
Write-Host 'PASS: PE32+ AMD64 DLL (binary COFF header verified).'
$imports = Get-Content -Raw (Join-Path $root 'imports.txt')
if ($imports -match '(?i)(libssl|libcrypto|libwinpthread|libstdc\+\+|libgcc|vcruntime|msvcp).*\.dll') { throw 'Unexpected dynamic build-time runtime dependency.' }
$exports = Get-Content (Join-Path $root 'exports.txt') | ForEach-Object {
  if ($_ -match '^\s*\d+\s+[A-Fa-f0-9]+\s+[A-Fa-f0-9]+\s+(\w+)(?:\s*=\s*\w+)?\s*$') { $Matches[1] }
}
if ((($exports | Sort-Object) -join ',') -cne 'DestroyObject,GetClassNames,GetClassObject,SetPlatformCapabilities') { throw 'NativeAPI exports changed.' }
$test = Join-Path $out 'Release/roctdown_tls_windows_loader.exe'
& $test --check-load
if ($LASTEXITCODE -ne 0) { throw 'Win64 NativeAPI load, interface or unload test failed.' }
$fixtureRoot = if ($env:ROCTDOWN_TLS_FIXTURE_ROOT) { $env:ROCTDOWN_TLS_FIXTURE_ROOT } else { Join-Path $root 'tls-fixtures' }
$null = New-Item -ItemType Directory -Path $fixtureRoot -Force
for ($item=Get-Item -LiteralPath $fixtureRoot; $null -ne $item; $item=$item.Parent) {
    if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'Synthetic fixture directory has a reparse ancestor.' }
}
$env:ROCTDOWN_TLS_FIXTURE_ROOT = $fixtureRoot
& python.exe (Join-Path $native 'tests/native_tls_windows_check.py') $test
if ($LASTEXITCODE -ne 0) { throw 'Synthetic TLS smoke failed.' }
Get-FileHash -LiteralPath (Join-Path $out 'Release/MCPHttpTransport.dll') -Algorithm SHA256 |
    Format-List | Tee-Object -FilePath (Join-Path $root 'MCPHttpTransport.sha256.txt')
Write-Host 'PASS: MSVC Win64 build, exact exports, OS-only imports, four ABI load cycles and synthetic TLS traffic; no UPP validation.'
