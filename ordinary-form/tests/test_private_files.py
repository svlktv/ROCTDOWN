import os
from pathlib import Path, PureWindowsPath
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from onec_mcp_toolkit_proxy.private_files import _windows_private, require_private_file, WINDOWS_ACL_CHECK


class PrivateFiles(unittest.TestCase):
    @unittest.skipUnless(os.name=="posix", "POSIX mode assertions")
    def test_posix_rejects_broad_modes_and_symlinks(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"test-secret"
            p.write_text("synthetic")
            p.chmod(0o644)
            with self.assertRaises(ValueError):
                require_private_file(p)
            p.chmod(0o600)
            self.assertEqual(require_private_file(p),p)
            link=Path(td)/"redirect"
            link.symlink_to(p)
            with self.assertRaises(ValueError):
                require_private_file(link)

    def test_windows_uses_typed_acl_checker_not_posix_fallback(self):
        path=PureWindowsPath(r'C:/private/a-name with special chars.json')
        with patch.dict(os.environ,{"SystemRoot":r"C:\Windows"}):
            with patch("onec_mcp_toolkit_proxy.private_files.subprocess.run") as run:
                run.return_value.returncode=0
                _windows_private(path)
                command=run.call_args.args[0]
                self.assertIn("Get-Acl -LiteralPath",command[-1])
                self.assertIn("GetAccessRules($true, $true",command[-1])
                self.assertIn("AreAccessRulesProtected",command[-1])
                self.assertNotIn(str(path),command[-1])
                self.assertEqual(run.call_args.kwargs["env"]["ROCTDOWN_ACL_CHECK_TARGET"],str(path))
                self.assertEqual(run.call_args.kwargs["stdout"],subprocess.DEVNULL)
                run.return_value.returncode=3
                with self.assertRaisesRegex(ValueError,"ACL is not private"):
                    _windows_private(path)
                run.side_effect=OSError("cannot get ACL")
                with self.assertRaisesRegex(ValueError,"Cannot verify"):
                    _windows_private(path)

    def test_windows_unc_and_relative_refused(self):
        for p in (PureWindowsPath("secrets/a"),PureWindowsPath("//a-server/a-share/cert.key")):
            with self.assertRaisesRegex(ValueError,"local absolute"):
                _windows_private(p)


if __name__=="__main__": unittest.main()
