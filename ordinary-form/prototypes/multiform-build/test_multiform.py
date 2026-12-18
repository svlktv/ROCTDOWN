"""Negative controls for the multifunction EPF structural acceptance gate."""
import os
from pathlib import Path
import shutil
import tempfile
import unittest

from v8unpack.v8unpack import extract
from multiform import EDITOR, MAIN, OPTIONS, REPO, SERVER_FORM, check_roundtrip, load, save


class ContainerGate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.resources=tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.resources.cleanup)
        cls.root=Path(cls.resources.name)
        cls.base=cls.root/"base"
        cls.actual=cls.root/"actual"
        baseline=os.getenv("ROCTDOWN_BASELINE_EPF",str(REPO/"build/ROCTDOWN_Ordinary_Remote_Test_x64.epf"))
        extract(baseline,str(cls.base),**OPTIONS)
        extract(os.environ["ROCTDOWN_MULTIFORM_EPF"],str(cls.actual),**OPTIONS)

    def rejected(self, regex, change, external_expectation=False):
        with tempfile.TemporaryDirectory(dir=self.root) as scratch:
            broken=Path(scratch)/"mutated"
            shutil.copytree(self.actual,broken)
            change(broken)
            with self.assertRaisesRegex(ValueError,regex):
                check_roundtrip(self.actual if external_expectation else broken,broken,self.base)

    def test_exact_package_passes(self):
        found=check_roundtrip(self.actual,self.actual,self.base)
        self.assertEqual(len(found),5)
        self.assertEqual(sum(f["buttons"] for f in found.values()),52)
        self.assertEqual(sum(f["bound_attributes"] for f in found.values()),25)
        self.assertEqual(found[SERVER_FORM]["buttons"],32)
        self.assertEqual(found[SERVER_FORM]["bound_attributes"],10)
        self.assertEqual(sum(f["tables"] for f in found.values()),2)

    def test_default_cannot_change(self):
        def modify(r):
            p=r/"ExternalDataProcessor.json"; m=load(p); body=m["header"][0][3][1]; body[1][4]=body[5][-1]; save(p,m)
        self.rejected("Changed default form",modify)

    def test_duplicate_registration_rejected(self):
        def modify(r):
            p=r/"ExternalDataProcessor.json"; m=load(p); refs=m["header"][0][3][1][5]; refs[-1]=refs[-2]; save(p,m)
        self.rejected("Duplicate or missing form list",modify)

    def test_new_action_on_main_rejected(self):
        def modify(r):
            p=r/"Form"/MAIN/"Form.obj.bsl"
            p.write_text(p.read_text(encoding="utf-8-sig")+"\n// Changed main\n",encoding="utf-8")
        self.rejected("Main form differed",modify)

    def test_native_payload_cannot_change(self):
        def modify(r):
            candidates=[p for p in (r/"Template").rglob("*") if p.is_file()]
            p=max(candidates,key=lambda f:f.stat().st_size)
            p.write_bytes(p.read_bytes()+b"\x00")
        self.rejected("Original NativeAPI assets differ",modify)

    def test_owner_type_cannot_point_to_standalone(self):
        def modify(r):
            p=r/"Form"/EDITOR/"Form.elem.json"
            elem=load(p)
            elem["props"][0]["raw"][5][1][1]="8f7b69ae-5098-5b9a-bb8e-f6a089e08717"
            save(p,elem)
        self.rejected("invalid owner type",modify)

    def test_broken_button_handler_rejected(self):
        def modify(r):
            p=r/"Form"/EDITOR/"Form.elem.json"
            elem=load(p)
            e=next(n for n in elem["tree"] if n["type"]=="Button")
            elem["data"][f"{e['page']}/{e['name']}"]["raw"][2][2][1][2][1]='"НесуществующийОбработчик"'
            save(p,elem)
        self.rejected("no such button handler",modify)

    def test_server_form_is_not_a_live_dispatcher(self):
        def modify(r):
            p=r/"Form"/SERVER_FORM/"Form.obj.bsl"
            # Inject a reference to a forbidden provider method. Never run BSL.
            p.write_text(p.read_text(encoding="utf-8-sig")+"\n// ОФПровайдер.ЗапуститьСерверMCP\n",encoding="utf-8")
        self.rejected("server profile is read-only",modify)

    def test_changed_helper_bsl_cannot_roundtrip(self):
        def modify(r):
            p=r/"Form"/EDITOR/"Form.obj.bsl"
            p.write_text(p.read_text(encoding="utf-8-sig")+"\n// Changed helper\n",encoding="utf-8")
        self.rejected("BSL bytes changed",modify,external_expectation=True)


if __name__=="__main__":
    unittest.main()
