from pathlib import Path
import json
import tempfile
import unittest
from psd_delivery import deliver
from test_psd_contract import synthetic_psd


class DeliveryTests(unittest.TestCase):
    def test_valid_and_invalid_delivery(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, roles, dest = (root / n for n in ("source.psd", "roles.json", "out.psd"))
            source.write_bytes(synthetic_psd([("Base", [])]))
            roles.write_text(json.dumps({"layers": [
                {"id": "0", "role": "base", "color": "#112233"}
            ]}), encoding="utf8")
            deliver(source, roles, dest)
            self.assertEqual(dest.read_bytes(), source.read_bytes())
            with self.assertRaises(ValueError):
                deliver(source, roles, dest)
            bad = root / "bad.psd"
            source.write_bytes(b"invalid")
            with self.assertRaises(ValueError):
                deliver(source, roles, bad)
            self.assertFalse(bad.exists())
