# -*- coding: utf-8 -*-
"""build_single_html：组装、占位符替换、转义、体积报告、CLI。"""
import json, pathlib, re, subprocess, sys, tempfile, unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
FX = ROOT / "tests" / "fixtures"
sys.path.insert(0, str(ROOT / "scripts"))
import build_single_html as b  # noqa: E402

TPL = (FX / "mini_template.html").read_text("utf-8")
PAY = json.loads((FX / "mini_payload.json").read_text("utf-8"))
META = {"title": "测试成果", "version": "0.1", "date": "2026-12-08", "author": "陈鋆"}
MEDIA = {"img-map": str(FX / "dot.webp")}


def build(payload=PAY, media=MEDIA, vendor=ROOT / "vendor"):
    return b.build(TPL, payload, None, media, META, vendor)


class BuildTest(unittest.TestCase):
    def test_placeholders_replaced_and_leaflet_images_inlined(self):
        html = build()
        self.assertIn("data:image/png;base64,", html)
        for bad in ["{{", "__TOTAL__", "url(images/"]:
            self.assertNotIn(bad, html)
        self.assertIn("<title>测试成果 · v0.1</title>", html)
        self.assertIn('data-meta="date">2026-12-08<', html)

    def test_payload_block_is_json_roundtrippable_and_lt_escaped(self):
        html = build()
        m = re.search(r"<!--PAYLOAD_START-->(.*?)<!--PAYLOAD_END-->", html, re.S)
        self.assertTrue(m, "缺少 PAYLOAD 标记")
        json_text = re.search(r"<script[^>]*>(.*)</script>", m.group(1), re.S).group(1)
        self.assertNotIn("</script", json_text)
        data = json.loads(json_text)
        self.assertEqual(data["stations"], PAY["stations"])
        self.assertEqual(data["meta"]["version"], "0.1")

    def test_payload_with_closing_script_tag_in_value_is_escaped_not_emitted_raw(self):
        payload = {"stations": [{"name": "</script><b>"}], "n": 1}
        html = build(payload=payload)
        self.assertNotIn("</script><b>", html)
        self.assertIn("\\u003c/script>", html)
        m = re.search(r"<!--PAYLOAD_START-->(.*?)<!--PAYLOAD_END-->", html, re.S)
        data = json.loads(re.search(r"<script[^>]*>(.*)</script>", m.group(1), re.S).group(1))
        self.assertEqual(data["stations"][0]["name"], "</script><b>")

    def test_library_closing_script_is_escaped(self):
        with tempfile.TemporaryDirectory() as d:
            v = pathlib.Path(d)
            (v / "leaflet").mkdir(); (v / "echarts").mkdir()
            (v / "leaflet" / "leaflet.js").write_text("var x = '</script>';", "utf-8")
            (v / "leaflet" / "leaflet.css").write_text(".a{background:url(images/layers.png)}", "utf-8")
            (v / "echarts" / "echarts.min.js").write_text("var y = 1;", "utf-8")
            html = build(vendor=v)
        self.assertIn("var x = '<\\/script>';", html)
        self.assertNotIn("</script>';", html)

    def test_media_block_generated_with_mime(self):
        html = build()
        self.assertRegex(html, r'<script type="application/base64" id="img-map" data-mime="image/webp">[A-Za-z0-9+/=]+</script>')
        self.assertIn("<!-- MEDIA:START -->", html)

    def test_size_report_sums(self):
        html = build(); r = b.size_report(html)
        for k in ["total_bytes", "lib_bytes", "media_b64_bytes", "payload_bytes", "code_bytes"]:
            self.assertGreater(r[k], 0, k)
        self.assertEqual(r["total_bytes"], len(html.encode("utf-8")))
        self.assertGreater(r["lib_bytes"], 1_000_000)

    def test_cli_writes_versioned_file(self):
        with tempfile.TemporaryDirectory() as d:
            r = subprocess.run([sys.executable, str(ROOT / "scripts" / "build_single_html.py"), "--template", str(FX / "mini_template.html"),
                                "--payload", str(FX / "mini_payload.json"), "--media", f"img-map={FX / 'dot.webp'}",
                                "--title", "测试成果", "--version", "0.1", "--author", "陈鋆", "--out", d],
                               capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(r.returncode, 0, r.stderr)
            files = list(pathlib.Path(d).glob("*.html"))
            self.assertEqual(len(files), 1)
            self.assertRegex(files[0].name, r"^测试成果_v0\.1_\d{8}\.html$")
            self.assertIn("MB", r.stdout)


if __name__ == "__main__":
    unittest.main()


class UpdateTest(unittest.TestCase):
    def _v01(self):
        return build()

    def test_patch_bump_replaces_only_payload_block_version_and_date(self):
        import datetime
        old = self._v01(); today = datetime.date.today().isoformat()
        new, ver, date = b.update_payload(old, {"x": 2}, "patch", today)
        self.assertEqual(ver, "0.2"); self.assertEqual(date, today)
        m = re.search(r"<!--PAYLOAD_START-->(.*?)<!--PAYLOAD_END-->", new, re.S)
        data = json.loads(re.search(r"<script[^>]*>(.*)</script>", m.group(1), re.S).group(1))
        self.assertEqual(data["x"], 2); self.assertEqual(data["meta"]["version"], "0.2")
        strip = lambda h, v, d: re.sub(r"本文件约 [^<]*?其余为页面代码。", "SIZE", re.sub(r"<!--PAYLOAD_START-->.*?<!--PAYLOAD_END-->", "", h, flags=re.S)).replace(f"v{v}", "vX").replace(f">{d}<", ">DATE<")
        self.assertEqual(strip(new, "0.2", today), strip(old, "0.1", META["date"]), "块外只允许版本号与日期变化")

    def test_minor_bump(self):
        new, ver, _ = b.update_payload(self._v01(), {"x": 2}, "minor", "2026-12-09")
        self.assertEqual(ver, "1.0"); self.assertIn("v1.0", new); self.assertNotIn("v0.1", new)

    def test_missing_marker_raises(self):
        with self.assertRaisesRegex(ValueError, "PAYLOAD 标记缺失"):
            b.update_payload("<html><body>x</body></html>", {"x": 2}, "patch", "2026-12-09")

    def test_cli_update_writes_new_versioned_file(self):
        import datetime
        with tempfile.TemporaryDirectory() as d:
            p = b.write_out(self._v01(), META["title"], "0.1", META["date"], d)
            r = subprocess.run([sys.executable, str(ROOT / "scripts" / "build_single_html.py"), "--update", str(p), "--payload", str(FX / "mini_payload.json"),
                                "--bump", "patch", "--out", d], capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(r.returncode, 0, r.stderr)
            files = sorted(x.name for x in pathlib.Path(d).glob("*.html"))
            self.assertEqual(files, [f"测试成果_v0.1_20261208.html", f"测试成果_v0.2_{datetime.date.today().strftime('%Y%m%d')}.html"])


class RobustnessTest(unittest.TestCase):
    def test_media_markers_on_separate_lines_still_generate_block(self):
        tpl = TPL.replace("<!-- MEDIA:START --><!-- MEDIA:END -->", "<!-- MEDIA:START -->\n<!-- MEDIA:END -->")
        html = b.build(tpl, PAY, None, MEDIA, META, ROOT / "vendor")
        self.assertIn('id="img-map"', html)

    def test_media_without_markers_raises(self):
        tpl = TPL.replace("<!-- MEDIA:START --><!-- MEDIA:END -->", "")
        with self.assertRaisesRegex(ValueError, "MEDIA"):
            b.build(tpl, PAY, None, MEDIA, META, ROOT / "vendor")

    def test_title_and_author_html_escaped(self):
        meta = dict(META, title="修水<干流>&方案", author="A&B")
        html = b.build(TPL, PAY, None, {}, meta, ROOT / "vendor")
        self.assertIn("<title>修水&lt;干流&gt;&amp;方案 · v0.1</title>", html)
        self.assertIn('编制：<span data-meta="author">A&amp;B</span>', html)

    def test_output_filename_replaces_windows_illegal_chars(self):
        import tempfile
        p = b.write_out("<html></html>", "2026方案：修河? 版本/二", "0.1", "2026-12-09", tempfile.mkdtemp())
        self.assertNotRegex(p.name, r'[:?*/\\<>|"]')
        self.assertTrue(p.name.startswith("2026方案_修河_ 版本_二"), p.name)

    def test_update_without_geo_inherits_old_geo(self):
        old = b.build(TPL, PAY, {"type": "FeatureCollection", "features": []}, {}, META, ROOT / "vendor")
        new, ver, _ = b.update_payload(old, {"x": 1}, "patch", "2026-12-09")
        m = re.search(r"<!--PAYLOAD_START-->(.*?)<!--PAYLOAD_END-->", new, re.S)
        data = json.loads(re.search(r"<script[^>]*>(.*)</script>", m.group(1), re.S).group(1))
        self.assertIn("geo", data); self.assertEqual(data["x"], 1)


class BuildHardeningTest(unittest.TestCase):
    """P0-6 / P2-4 / P2-5"""
    def test_payload_with_meta_key_raises(self):
        with self.assertRaisesRegex(ValueError, "meta"):
            b.build(TPL, dict(PAY, meta={"source": "水文局"}), None, {}, META, ROOT / "vendor")

    def test_update_replaces_version_only_in_title_and_meta_tags(self):
        old = build().replace("<p>{{SIZE_INFO}}</p>", "")  # 去掉体积自述便于比对
        old = old.replace("</main>", "<p class='note'>说明：本文基于 v0.1 版数据</p></main>")
        new, ver, _ = b.update_payload(old, {"x": 1}, "patch", "2026-12-09")
        self.assertIn("说明：本文基于 v0.1 版数据", new, "正文中的同形文本不应被改")
        self.assertIn("<title>测试成果 · v0.2</title>", new)
        self.assertNotIn('data-meta="version">v0.1<', new)
        self.assertIn('data-meta="version">v0.2<', new)

    def test_update_refreshes_size_info(self):
        old = build()
        self.assertIn("本文件约", old)
        new, _, _ = b.update_payload(old, {"pad": "x" * 300_000}, "patch", "2026-12-09")
        self.assertNotIn("__TOTAL__", new)
        m = re.search(r"本文件约 ([\d.]+) MB", new)
        self.assertTrue(m, "缺少体积自述")
        self.assertLess(abs(float(m.group(1)) - len(new.encode("utf-8")) / 1e6), 0.05)

    def test_title_with_escaped_quote_gives_correct_filename(self):
        old = b.build(TPL, PAY, None, {}, dict(META, title='说"明'), ROOT / "vendor")
        with tempfile.TemporaryDirectory() as d:
            p = b.write_out(old, '说_明', "0.1", META["date"], d)
            r = subprocess.run([sys.executable, str(ROOT / "scripts" / "build_single_html.py"), "--update", str(p), "--payload", str(FX / "mini_payload.json"),
                                "--bump", "patch", "--out", d], capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(r.returncode, 0, r.stderr)
            names = [f.name for f in pathlib.Path(d).glob("*v0.2*.html")]
            self.assertEqual(names, [f"说_明_v0.2_{__import__('datetime').date.today().strftime('%Y%m%d')}.html"], names)

    def test_media_base64_computed_once(self):
        calls = {"n": 0}; orig = b.base64.b64encode
        def counting(data): calls["n"] += 1; return orig(data)
        b.base64.b64encode = counting
        try:
            build()
        finally:
            b.base64.b64encode = orig
        self.assertLessEqual(calls["n"], 3, f"base64 调用 {calls['n']} 次（应为 layers.png、layers-2x.png、媒体各一次）")


class SizeInfoTruthTest(unittest.TestCase):
    """MiniMax 实测：删掉 {{ECHARTS_JS}} 后自述仍写“库代码 1.20 MB”，比文件还大。"""
    def test_size_info_reflects_actually_injected_libs(self):
        tpl = TPL.replace("<script>{{ECHARTS_JS}}</script>\n", "")
        html = b.build(tpl, PAY, None, {}, dict(META, title="无图表"), ROOT / "vendor")
        self.assertNotIn("Licensed to the Apache Software Foundation", html, "ECharts 应已不在产物里")
        r = b.size_report(html)
        self.assertLess(r["lib_bytes"], 0.4e6, f"没注入 ECharts 时库体积应只有 Leaflet，实得 {r['lib_bytes']/1e6:.2f} MB")
        self.assertGreater(r["code_bytes"], 0, "页面代码体积不应为 0")
        m = re.search(r"库代码（([^）]*)）([\d.]+) MB", html)
        self.assertTrue(m, "缺少体积自述")
        self.assertNotIn("ECharts", m.group(1), f"没注入 ECharts 时不该写进去：{m.group(0)}")
        self.assertLess(abs(float(m.group(2)) - r["lib_bytes"] / 1e6), 0.05)

    def test_size_info_with_both_libs(self):
        html = build()
        m = re.search(r"库代码（([^）]*)）([\d.]+) MB", html)
        self.assertIn("Leaflet", m.group(1)); self.assertIn("ECharts", m.group(1))
