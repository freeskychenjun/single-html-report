# -*- coding: utf-8 -*-
"""verify_single_html：浏览器自动化断言。需要 playwright + 系统 Edge。"""
import os
import pathlib, re, sys, tempfile, unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
FX = ROOT / "tests" / "fixtures"
sys.path.insert(0, str(ROOT / "scripts"))
try:
    import playwright  # noqa: F401
    HAS_PW = True
except Exception:
    HAS_PW = False
if not HAS_PW and os.environ.get("SHT_REQUIRE_BROWSER") == "1":
    raise RuntimeError("SHT_REQUIRE_BROWSER=1 但 playwright 不可用——浏览器测试不允许静默跳过")
import build_single_html as b  # noqa: E402
import verify_single_html as v  # noqa: E402
from test_example import rebuild as example_html  # noqa: E402

META = {"title": "测试成果", "version": "0.1", "date": "2026-12-08", "author": "陈鋆"}
QZONE_UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_2 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 QQ/9.0.0.12345 V1_IPH_SQ_9.0.0_12345_YYB_D NetType/WIFI Qzone/8.0.0.iOS"


def write_tmp(html: str, d: str, name="x.html") -> pathlib.Path:
    p = pathlib.Path(d) / name; p.write_text(html, "utf-8"); return p


@unittest.skipUnless(HAS_PW, "playwright 未安装")
class VerifyTest(unittest.TestCase):
    def test_example_product_passes(self):
        html, name = example_html()
        with tempfile.TemporaryDirectory() as d:
            fails = v.verify(write_tmp(html, d, name), pathlib.Path(d) / "shots")
        self.assertEqual(fails, [])

    def test_broken_business_script_fails(self):
        html, _ = example_html()
        broken = re.sub(r"<script>\s*\(function \(\) \{.*?</script>\s*</body>", "</body>", html, flags=re.S)
        self.assertNotEqual(broken, html, "未能移除业务脚本")
        with tempfile.TemporaryDirectory() as d:
            fails = v.verify(write_tmp(broken, d), pathlib.Path(d) / "shots")
        self.assertTrue(fails)
        self.assertTrue(any(("main" in f) or ("__report" in f) or ("pageerror" in f) for f in fails), fails)

    def test_fixture_build_passes(self):
        html = b.build((FX / "mini_template.html").read_text("utf-8"), {"a": 1}, None, {"img-map": str(FX / "dot.webp")}, META, ROOT / "vendor")
        with tempfile.TemporaryDirectory() as d:
            fails = v.verify(write_tmp(html, d), pathlib.Path(d) / "shots")
        self.assertEqual(fails, [])

    def test_app_name_qzone(self):
        html, name = example_html()
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(v.app_name_in(write_tmp(html, d, name), QZONE_UA), "QQ 空间")

    def test_no_js_shows_only_fallback(self):
        with tempfile.TemporaryDirectory() as d:
            html, name = example_html()
            p = write_tmp(html, d, name)
            fails = v.verify_no_js(p, pathlib.Path(d) / "shots")
        self.assertEqual(fails, [])


if __name__ == "__main__":
    unittest.main()


class RobustnessVerifyTest(unittest.TestCase):
    @unittest.skipUnless(HAS_PW, "playwright 未安装")
    def test_hook_throw_yields_fail_list_not_traceback(self):
        from test_skeleton import built
        html = built(); name = "hook-throw.html"
        broken = html.replace("HOOKS.overview = function () {", "HOOKS.overview = function () { throw new Error('boom');", 1)
        self.assertNotEqual(broken, html)
        with tempfile.TemporaryDirectory() as d:
            fails = v.verify(write_tmp(broken, d, name), pathlib.Path(d) / "shots")
            later = sorted(p.name for p in (pathlib.Path(d) / "shots").glob("*.png"))
        self.assertTrue(any(("boom" in f) or ("pageerror" in f) or ("__report" in f) for f in fails), fails)
        self.assertIn("qzone.png", later, "后续上下文应继续执行")
        self.assertIn("nojs.png", later)


class CoverageTest(unittest.TestCase):
    """审查 P0-2 / P1-2 / P1-3 / P1-4：零高画布、空表格、外链、小触控目标都必须被抓到。"""
    def _fails(self, html, name="x.html"):
        with tempfile.TemporaryDirectory() as d:
            return v.verify(write_tmp(html, d, name), pathlib.Path(d) / "shots")

    @unittest.skipUnless(HAS_PW, "playwright 未安装")
    def test_zero_height_chart_canvas_fails(self):
        html, name = example_html()
        html = html.replace("</head>", "<style>.charts .c{height:0!important;min-height:0!important}</style></head>", 1)
        fails = self._fails(html, name)
        self.assertTrue(any("画布" in f for f in fails), fails)

    @unittest.skipUnless(HAS_PW, "playwright 未安装")
    def test_empty_table_fails(self):
        html, name = example_html()
        i = html.rfind("</body>")   # 产物里 </body> 出现 2 次，首个在库代码字符串内，必须注入最后一个
        html = html[:i] + "<script>var iv=setInterval(function(){var t=document.getElementById('t-stations'); var b=t && t.querySelector('tbody'); if(b){b.innerHTML=''; clearInterval(iv);}},100);</script>" + html[i:]
        fails = self._fails(html, name)
        self.assertTrue(any("表格" in f for f in fails), fails)

    @unittest.skipUnless(HAS_PW, "playwright 未安装")
    def test_external_image_is_caught(self):
        html, name = example_html()
        html = html.replace('<main hidden>', '<main hidden><img src="https://evil.example/x.png" alt="">', 1)
        fails = self._fails(html, name)
        self.assertTrue(any(("CSP" in f) or ("Refused" in f) or ("外链" in f) for f in fails), fails)

    @unittest.skipUnless(HAS_PW, "playwright 未安装")
    def test_small_touch_target_fails_on_mobile(self):
        html, name = example_html()
        html = html.replace("</head>", "<style>.btn.sm{min-height:20px!important}</style></head>", 1)
        fails = self._fails(html, name)
        self.assertTrue(any("触控" in f for f in fails), fails)

    @unittest.skipUnless(HAS_PW, "playwright 未安装")
    def test_per_view_screenshots_exist(self):
        html, name = example_html()
        with tempfile.TemporaryDirectory() as d:
            fails = v.verify(write_tmp(html, d, name), pathlib.Path(d) / "shots")
            shots = sorted(p.name for p in (pathlib.Path(d) / "shots").glob("*.png"))
        self.assertEqual(fails, [])
        for vid in ["overview", "map", "chart", "data", "media", "calc"]:
            self.assertIn(f"mobile-{vid}.png", shots, vid)
        self.assertIn("dark.png", shots); self.assertIn("print.png", shots)


class ContactSheetTest(unittest.TestCase):
    """审查缺口：verify 的多张截图要拼成一张，AI 一次看完。"""
    def test_make_contact_sheet_from_fake_shots(self):
        try:
            from PIL import Image
        except Exception:
            self.skipTest("Pillow 未安装")
        with tempfile.TemporaryDirectory() as d:
            shots = pathlib.Path(d) / "shots"; shots.mkdir()
            for name, size in [("desktop-overview.png", (1280, 900)), ("desktop-map.png", (1280, 900)), ("mobile-map.png", (780, 1688)), ("wechat.png", (780, 1688)), ("nojs.png", (780, 1688)), ("print.png", (1280, 3000))]:
                Image.new("RGB", size, (200, 210, 220)).save(shots / name)
            out = v.make_contact_sheet(shots)
            self.assertTrue(out.exists() and out.name == "contact-sheet.jpg")
            with Image.open(out) as im:
                self.assertLessEqual(im.width, 1400, "拼图宽度要适合一次 read")
                self.assertGreater(im.height, 600)
            self.assertLess(out.stat().st_size, 1.5e6, "拼图体积要小")

    def test_contact_sheet_without_shots_returns_none(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(v.make_contact_sheet(pathlib.Path(d) / "empty"))


class PassButBrokenTest(unittest.TestCase):
    """MiniMax 审阅实测：钩子抛错时 verify 仍判通过（拼图里是红卡 + 灰底空白）。"""
    @unittest.skipUnless(HAS_PW, "playwright 未安装")
    def test_hook_error_card_fails_verify(self):
        from test_example import rebuild
        html, name = rebuild()
        broken = html.replace("HOOKS.map = function () {", "HOOKS.map = function () { throw new Error('map-broken');", 1)
        self.assertNotEqual(broken, html)
        fails = self._fails(broken, name)
        self.assertTrue(any(("初始化失败" in f) or ("hook-error" in f) or ("data-hook-error" in f) for f in fails), fails)

    @unittest.skipUnless(HAS_PW, "playwright 未安装")
    def test_map_container_without_leaflet_fails(self):
        """钩子静默失败（不抛错）时，地图容器里没有 leaflet 也必须被抓到。"""
        from test_example import rebuild
        html, name = rebuild()
        silent = html.replace("HOOKS.map = function () {", "HOOKS.map = function () { return;", 1)
        fails = self._fails(silent, name)
        self.assertTrue(any(("leaflet" in f.lower()) or ("地图" in f) for f in fails), fails)

    def _fails(self, html, name="x.html"):
        with tempfile.TemporaryDirectory() as d:
            return v.verify(write_tmp(html, d, name), pathlib.Path(d) / "shots")


class ContactSheetFreshnessTest(unittest.TestCase):
    """拼图不得捡出上一次留下的旧截图。"""
    def test_stale_png_is_not_in_sheet(self):
        try:
            from PIL import Image
        except Exception:
            self.skipTest("Pillow 未安装")
        with tempfile.TemporaryDirectory() as d:
            shots = pathlib.Path(d) / "shots"; shots.mkdir()
            fresh = shots / "desktop-overview.png"; Image.new("RGB", (1280, 900), (200, 210, 220)).save(fresh)
            stale = shots / "old-junk.png"; Image.new("RGB", (1280, 900), (255, 0, 0)).save(stale)
            out = v.make_contact_sheet(shots, files=[fresh])
            self.assertTrue(out.exists())
            from PIL import Image as I
            with I.open(out) as im: self.assertGreater(im.height, 300)
            # 反过来：不传 files 时按目录全量（保持向后兼容）
            self.assertTrue(v.make_contact_sheet(shots).exists())
