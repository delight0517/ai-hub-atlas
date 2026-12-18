import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

import atlas_validate_psd as cli


class CliTests(unittest.TestCase):
    def test_invalid_input_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            psd = Path(tmp) / "fixture.psd"
            declarations = Path(tmp) / "roles.json"
            psd.write_bytes(b"invalid")
            declarations.write_text("{}", encoding="utf8")
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                status = cli.main([str(psd), str(declarations)])
            self.assertEqual(status, 1)
            self.assertFalse(json.loads(output.getvalue())["ok"])

    def test_missing_file_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                status = cli.main([str(Path(tmp) / "missing"), "unused"])
            self.assertEqual(status, 1)
            self.assertIn("errors", json.loads(output.getvalue()))

    def test_synthetic_success(self):
        from test_psd_contract import synthetic_psd
        with tempfile.TemporaryDirectory() as tmp:
            psd = Path(tmp) / "fixture.psd"
            roles = Path(tmp) / "roles.json"
            psd.write_bytes(synthetic_psd([("Base", [])]))
            roles.write_text(json.dumps({"layers": [
                {"id": "0", "role": "base", "color": "#112233"}
            ]}), encoding="utf8")
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                status = cli.main([str(psd), str(roles)])
            self.assertEqual(status, 0)
            self.assertTrue(json.loads(output.getvalue())["ok"])
