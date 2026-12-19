"""Exercise advisory decision recording through the actual stdout-only CLI."""
from hashlib import sha256
import json
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest

from test_picked_dimension_witnesses import fixture


class DimensionAdvisory(unittest.TestCase):
    def test_only_preference_and_exact_residuals_without_writes(self):
        source, pick = fixture()
        def raw(p):
            return json.dumps({"profile":"explicit-axis-picks-stack-v1","plot_unit":"pt",
                               "written_unit":"mm","panels":[{"id":"A","pick_manifest":p}]}).encode()

        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            script = Path(__file__).resolve().parents[1] / "tools" / "record_dimension_advisory.py"

            def check(pdf, picks, changes=None, decision_override=None):
                decision = {"profile":"advisory-dimension-choice-v1",
                            "pick_manifest_sha256":sha256(picks).hexdigest(),
                            "source_pdf_sha256":[sha256(pdf).hexdigest()],
                            "selected":{"panel_id":"A","witness":"building_x"},
                            "rationale":"Confirm the footprint before correcting the drawing."}
                decision.update(changes or {})
                inputs = {"source.pdf":pdf,"pick.json":picks,
                          "review.json":decision_override or json.dumps(decision).encode()}
                for k,v in inputs.items():
                    (d/k).write_bytes(v)
                complete = subprocess.run([sys.executable,"-B",str(script),"pick.json","review.json",
                                           "--pdf","source.pdf"],cwd=d,env=os.environ.copy(),capture_output=True,
                                          timeout=20)
                self.assertEqual({f.name:f.read_bytes() for f in d.iterdir()}, inputs)
                return complete

            p = raw(pick)
            good = check(source,p)
            self.assertEqual(good.returncode,0,good.stderr)
            out = json.loads(good.stdout)
            self.assertEqual(out["status"],"revision_required")
            self.assertEqual(out["plot_minus_written_mm_exact"]["A"]["site_x"],"225/2")
            self.assertEqual(out["pick_manifest_sha256"],sha256(p).hexdigest())
            self.assertNotIn("can_construct_model",out)
            self.assertNotIn("token",out)
            self.assertEqual(out["reviewer_declared_choice"],{"panel_id":"A","witness":"building_x"})
            alike = source.replace(b"237.25",b"235.00")
            pick["picks"]["site_x"]["line_endpoints_pt"][2] = "235.00"
            pick["pdf_sha256"] = sha256(alike).hexdigest()
            for pdf,picks,changes,override,want in [
                (source,p+b" ",{"pick_manifest_sha256":sha256(p).hexdigest()},None,b"pick manifest bytes"),
                (source+b"\n",p,{"source_pdf_sha256":[sha256(source).hexdigest()]},None,b"original PDF bytes"),
                (source,b'{"status":"verified"}',None,None,b"evidence fields"),
                (source,p,{"selected":{"panel_id":"B","witness":"building_x"}},None,b"not verified"),
                (source,p,{"selected":{}},None,b"evidence fields"),
                (source,p,{"rationale":"test\u202e"},None,b"rationale"),
                (source,p,{"rationale":"x"*501},None,b"rationale"),
                (source,p,None,b'{"profile": 1, "profile": 2}',b"Duplicate"),
                (alike,raw(pick),None,None,b"No conflicting"),
            ]:
                with self.subTest(want=want):
                    refused=check(pdf,picks,changes,override)
                    self.assertEqual(refused.returncode,2,refused.stderr)
                    self.assertEqual(refused.stdout,b"")
                    self.assertIn(want.lower(),refused.stderr.lower())
