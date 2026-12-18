"""Refuse optional gateway credentials unless the hosting OS enforces private access."""
import os
from pathlib import Path
import stat
import subprocess

# The only variable input is a literal path stored separately in the child's
# environment. No private file contents are returned to Python or stdout here.
WINDOWS_ACL_CHECK = r"""
$ErrorActionPreference = 'Stop'
try {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    $allowed = @($id.User.Value, 'S-1-5-18', 'S-1-5-32-544')
    $file = Get-Item -LiteralPath $env:ROCTDOWN_ACL_CHECK_TARGET -Force
    if ($file.PSIsContainer -or ($file.Attributes -band [IO.FileAttributes]::ReparsePoint)) { exit 3 }
    $parent = $file.Directory
    if ($null -eq $parent -or ($parent.Attributes -band [IO.FileAttributes]::ReparsePoint)) { exit 3 }
    foreach ($item in @($parent, $file)) {
        $acl = Get-Acl -LiteralPath $item.FullName
        if (($item.PSIsContainer) -and (-not $acl.AreAccessRulesProtected)) { exit 3 }
        $owner = $acl.GetOwner([Security.Principal.SecurityIdentifier]).Value
        if ($allowed -notcontains $owner) { exit 3 }
        foreach ($rule in $acl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier])) {
            if (($rule.AccessControlType -eq [Security.AccessControl.AccessControlType]::Allow) -and
                ($allowed -notcontains $rule.IdentityReference.Value)) { exit 3 }
        }
    }
    exit 0
} catch { exit 3 }
"""


def _windows_private(path):
    if not path.is_absolute() or str(path).startswith("\\"):
        raise ValueError("Use a local absolute Windows path under the service account's private directory.")
    sysroot = os.environ.get("SystemRoot")
    if not sysroot:
        raise ValueError("Cannot verify Windows credential ACL: missing system root.")
    powershell = Path(sysroot) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    env = dict(os.environ, ROCTDOWN_ACL_CHECK_TARGET=str(path))
    try:
        process = subprocess.run([str(powershell), "-NoLogo", "-NoProfile", "-NonInteractive",
                                  "-Command", WINDOWS_ACL_CHECK], env=env,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 timeout=8, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError("Cannot verify private credential ACL in Windows PowerShell.") from exc
    if process.returncode:
        raise ValueError("Windows credential ACL is not private: use a local protected directory and grant access only to the service identity, SYSTEM, or Administrators.")


def require_private_file(path):
    p = Path(path)
    if not p.is_file() or p.is_symlink() or p.parent.is_symlink():
        raise ValueError("A required private credential file is missing or redirected.")
    if os.name == "nt":
        _windows_private(p)
    elif os.name == "posix":
        if stat.S_IMODE(p.stat().st_mode) & 0o077:
            raise ValueError("Use a private credential file (chmod 0600).")
    else:
        raise ValueError("The secure gateway requires Windows or POSIX private-file validation.")
    return p
