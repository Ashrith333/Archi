from hashlib import sha256
import json
import unittest

from marked_stack_ifc_receipt import PROFILE, frame, unframe


class IFCReceipt(unittest.TestCase):
    def test_exact_roundtrip_and_refusal(self):
        native = b"sample bytes"
        slabs = [{"level":f"L{i}", "top_mm":str(i), "through_void":i == 2} for i in range(1,6)]
        packed = frame(native, {"kind":PROFILE, "units":"mm", "bytes":len(native),
                               "ifc_sha256":sha256(native).hexdigest(), "slabs":slabs}, 128)
        head, data = unframe(packed,128)
        self.assertEqual(native,data)
        self.assertEqual(slabs,json.loads(head)["slabs"])
        for bad in (packed[:2], packed[:-1], packed[:-1]+b"X", b"\x00\x00\x08\x01"+packed[4:],
                    packed.replace(b'"L2"',b'"L3"'), packed.replace(b'"mm"',b'"in"'),
                    packed.replace(b'true',b'null'), packed.replace(b'"bytes"',b'"extra"')):
            with self.assertRaises(ValueError):
                unframe(bad,128)
