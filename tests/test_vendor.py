# -*- coding: utf-8 -*-
"""vendor 库文件存在性、版本与许可记录。"""
import unittest, pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
V = ROOT / "vendor"


class VendorFilesTest(unittest.TestCase):
    def test_leaflet_and_echarts_files_exist_nonempty(self):
        for rel in ["leaflet/leaflet.js", "leaflet/leaflet.css", "leaflet/layers.png", "leaflet/layers-2x.png", "echarts/echarts.min.js"]:
            p = V / rel
            self.assertTrue(p.is_file(), f"缺少 {rel}")
            self.assertGreater(p.stat().st_size, 100, f"{rel} 过小")

    def test_leaflet_version_string(self):
        self.assertIn("Leaflet 1.9.4", (V / "leaflet/leaflet.js").read_text("utf-8")[:2000])

    def test_echarts_license_header(self):
        self.assertIn("Apache", (V / "echarts/echarts.min.js").read_text("utf-8")[:500])

    def test_versions_md_records_license_and_source(self):
        md = (V / "VERSIONS.md").read_text("utf-8")
        for needle in ["Leaflet 1.9.4", "BSD-2-Clause", "ECharts 5.5.1", "Apache-2.0", "registry.npmmirror.com", "2026-12-08"]:
            self.assertIn(needle, md)


if __name__ == "__main__":
    unittest.main()
