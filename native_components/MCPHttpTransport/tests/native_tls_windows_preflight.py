#!/usr/bin/env python3
"""Independent early Windows smoke fixture compatibility. No DLL/1C required."""
import ctypes
import os
from pathlib import Path
import ssl
import subprocess
import sys
import tempfile

import native_tls_check as tests


def require_windows_path(file):
    if not file.is_absolute() or ctypes.windll.kernel32.GetDriveTypeW(file.anchor) != 3:
        raise ValueError("fixture path must use a fixed local drive")
    for p in (file, *file.parents):
        if not str(p).isascii():
            raise ValueError("fixture path not ASCII")
        attr=ctypes.windll.kernel32.GetFileAttributesW(str(p))
        if attr==-1 or attr & 0x400:
            raise ValueError("fixture path unexpectedly missing or reparse")


def require_private_acl(key):
    cmd=r"""
$acl = Get-Acl -LiteralPath $env:ROCTDOWN_CHECK_FIXTURE_KEY
$allowed=@([System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value,'S-1-5-18','S-1-5-32-544')
$sid=[System.Security.Principal.SecurityIdentifier]
if ($acl.GetOwner($sid).Value -notin $allowed) { throw 'Unapproved key-owner SID.' }
$rules=$acl.GetAccessRules($true,$true,$sid)
if (-not @($rules | Where-Object AccessControlType -eq Allow).Count) { throw 'Key has no allow ACE.' }
foreach ($rule in $rules) {
  if ($rule.AccessControlType -eq 'Allow' -and $rule.IdentityReference.Value -notin $allowed) {
    throw 'Unexpected allow trustee in generated key DACL.'
  }
}
"""
    subprocess.run(["pwsh","-NoProfile","-NonInteractive","-Command",cmd],check=True,
                   env={**os.environ,"ROCTDOWN_CHECK_FIXTURE_KEY":str(key)})


def main(root):
    root.mkdir(exist_ok=True)
    require_windows_path(root)
    with tempfile.TemporaryDirectory(prefix="preflight-",dir=root) as d:
        cert,key=Path(d)/"cert.pem",Path(d)/"key.pem"
        tests.generate(cert,key)
        require_windows_path(cert)
        require_windows_path(key)
        require_private_acl(key)
        server=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        server.load_cert_chain(cert,key,password=lambda:"")
        subprocess.run(["openssl","x509","-in",str(cert),"-noout","-checkhost",tests.DNS],
                       check=True,capture_output=True,text=True)
        subprocess.run(["openssl","x509","-in",str(cert),"-noout","-checkend","0"],
                       check=True,capture_output=True,text=True)
        info=ssl._ssl._test_decode_cert(str(cert))
        if ("DNS",tests.DNS) not in info.get("subjectAltName",()):
            raise ValueError("generated cert has no matching DNS SAN")
        tests.require_no_listener(tests.port())
        print("PASS early fixture preflight: fixed drive, no reparse, ACL owner/allow trustees, pair, SAN, validity, local port.")


if __name__=="__main__":
    if sys.platform!="win32":
        raise RuntimeError("requires Windows")
    main(Path(sys.argv[1]).absolute())
