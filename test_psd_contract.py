import unittest
from psd_contract import validate_manifest
from psd_reader import read_layers, validate_psd


def synthetic_psd(records):
    import struct

    def u32(n):
        return struct.pack(">I", n)

    def tag(key, value):
        return b"8BIM" + key + u32(len(value)) + value + b"\0" * (len(value) % 2)

    entries = []
    for name, tags in records:
        encoded = name.encode("ascii")
        pascal = bytes([len(encoded)]) + encoded
        pascal += b"\0" * (-len(pascal) % 4)
        extra = u32(0) + u32(0) + pascal + b"".join(tag(k, v) for k, v in tags)
        entries.append(bytes(16) + b"\0\0" + b"8BIMnorm" + bytes(4) + u32(len(extra)) + extra)
    info = struct.pack(">h", len(entries)) + b"".join(entries)
    section = u32(len(info)) + info + u32(0)
    header = b"8BPS" + struct.pack(">H", 1) + bytes(6) + struct.pack(">HIIHH", 3, 1, 1, 8, 3)
    return header + u32(0) + u32(0) + u32(len(section)) + section + bytes(2)


class PsdReaderTests(unittest.TestCase):
    def test_observed_types_and_group_end(self):
        import struct
        psd = synthetic_psd([("Group", [(b"lsct", struct.pack(">I", 1))]),
                             ("Title", [(b"TySh", b"")]), ("Base", []),
                             ("End", [(b"lsct", struct.pack(">I", 3))])])
        self.assertEqual([x["kind"] for x in read_layers(psd)], ["group", "text", "pixel"])
        declarations = {"layer_budget": 3, "required_editable_text": ["1"], "layers": [
            {"id": "0", "role": "group"}, {"id": "1", "role": "text"},
            {"id": "2", "role": "base", "color": "#123456"}]}
        self.assertTrue(validate_psd(psd, declarations)["ok"])
        declarations["layer_budget"] = 2
        self.assertFalse(validate_psd(psd, declarations)["ok"])

    def test_raster_text_and_missing_records_rejected(self):
        psd = synthetic_psd([("Raster title", [])])
        with self.assertRaises(ValueError):
            validate_psd(psd, {"layers": [{"id": "0", "role": "text", "editable": True}]})
        with self.assertRaises(ValueError):
            validate_psd(psd, {"layers": []})
        for broken in (psd[:20], b"not a PSD", psd[:40]):
            with self.assertRaises(ValueError):
                read_layers(broken)

    def test_duplicate_declared_colors(self):
        psd = synthetic_psd([("A", []), ("B", [])])
        result = validate_psd(psd, {"layers": [
            {"id": str(i), "role": "base", "color": "#123456"} for i in range(2)]})
        self.assertFalse(result["ok"])


class PsdContractTests(unittest.TestCase):
    def test_shared_colors_and_shading(self):
        result = validate_manifest({"layer_budget": 15, "layers": [
            {"id": "base", "role": "base", "color": "#Ab12Cd"},
            {"id": "shade", "role": "shading"},
            {"id": "title", "role": "text", "editable": True}],
            "required_editable_text": ["title"]})
        self.assertTrue(result["ok"])

    def test_rejects_split_colors_shading_and_raster_text(self):
        result = validate_manifest({"layer_budget": 3, "layers": [
            {"id": "a", "role": "base", "color": "#AB12CD"},
            {"id": "b", "role": "base", "color": "#ab12cd"},
            {"id": "s1", "role": "shading"},
            {"id": "s2", "role": "shading"}],
            "required_editable_text": ["title"]})
        self.assertFalse(result["ok"])
        self.assertEqual(len(result["errors"]), 4)

    def test_budget_is_optional_and_not_fixed_at_fifteen(self):
        layers = [{"id": str(i), "role": "other"} for i in range(16)]
        self.assertTrue(validate_manifest({"layers": layers})["ok"])
        self.assertTrue(validate_manifest({"layers": layers, "layer_budget": 20})["ok"])

    def test_invalid_input_fails_closed(self):
        for manifest in ({}, {"layers": []}, {"layers": [{"id": "a", "role": "base"}]},
                         {"layers": [{"id": "a", "role": "other"}], "layer_budget": True}):
            with self.assertRaises(ValueError):
                validate_manifest(manifest)



class PsdEndpointTests(unittest.TestCase):
    def test_http_contract_and_validation(self):
        import json
        import threading
        import urllib.request
        import urllib.error
        from http.server import HTTPServer
        from server import Handler
        with HTTPServer(("127.0.0.1", 0), Handler) as httpd:
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            base = "http://127.0.0.1:" + str(httpd.server_port)
            try:
                with urllib.request.urlopen(base + "/api/psd/contract", timeout=3) as response:
                    self.assertEqual(json.load(response)["version"], 1)
                body = json.dumps({"layer_budget": 1, "layers": [
                    {"id": "a", "role": "other"}, {"id": "b", "role": "other"}
                ]}).encode()
                request = urllib.request.Request(base + "/api/psd/validate", data=body,
                                                 headers={"Content-Type": "application/json"})
                with self.assertRaises(urllib.error.HTTPError) as error:
                    urllib.request.urlopen(request, timeout=3)
                self.assertEqual(error.exception.code, 422)
                self.assertFalse(json.load(error.exception)["ok"])
                import base64
                payload = {"psd_base64": base64.b64encode(
                    synthetic_psd([("Title", [(b"TySh", b"")])])).decode(),
                    "declarations": {"layers": [{"id": "0", "role": "text"}],
                                     "required_editable_text": ["0"]}}
                request = urllib.request.Request(base + "/api/psd/inspect",
                    data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(request, timeout=3) as response:
                    result = json.load(response)
                    self.assertTrue(result["ok"])
                    self.assertEqual(result["observed_layers"][0]["kind"], "text")
                    self.assertFalse(result["pixel_colors_verified"])
            finally:
                httpd.shutdown()
                thread.join(3)

if __name__ == "__main__":
    unittest.main()
