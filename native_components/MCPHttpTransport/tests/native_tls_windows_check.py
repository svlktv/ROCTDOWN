#!/usr/bin/env python3
"""Windows-specific DACL check plus the existing synthetic TLS matrix."""
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile

import native_tls_check as tests


def main(exe):
    if sys.platform != "win32":
        raise RuntimeError("The test targets a disposable Windows x64 worker.")
    with tempfile.TemporaryDirectory(prefix="roctdown-tls-acl-") as work:
        d=Path(work)
        cert,key,token=(d/n for n in ("cert.pem","key.pem","fixture-secret"))
        tests.generate(cert,key)
        token.write_text(secrets.token_urlsafe(32)+"\n",encoding="ascii")
        port=tests.port()
        name=f"{tests.DNS}:{port}"
        # This is an ephemeral synthetic key, not operator-installed material.
        subprocess.run(["icacls",str(key),"/grant","*S-1-1-0:(R)"],check=True,stdout=subprocess.DEVNULL)
        tests.refusal(exe,port,name,cert,key,token,"Everyone-read key refused")
        print("PASS: synthetic private key with Everyone read permission refused.")
    tests.main(exe)


if __name__=="__main__":
    main(Path(sys.argv[1]).resolve())
