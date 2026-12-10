# -*- coding: utf-8 -*-
"""skeleton.html：可组装、可过静态/动态检查、无业务残留、带全部标记与钩子。"""
import os
import json, pathlib, re, sys, tempfile, unittest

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
import check_single_html as c  # noqa: E402
import verify_single_html as v  # noqa: E402

SKEL = (ROOT / "templates" / "skeleton.html").read_text("utf-8")
SKILL_MD = (ROOT / "SKILL.md").read_text("utf-8")
META = {"title": "骨架测试", "version": "0.1", "date": "2026-12-08", "author": "测试"}


def built():
    return b.build(SKEL, {"items": [1, 2, 3]}, None, {}, META, ROOT / "vendor")


class SkeletonStructureTest(unittest.TestCase):
    def test_markers_and_hidden_shell_present(self):
        for needle in ["<!-- VIEWS:START -->", "<!-- VIEWS:END -->", "<!-- MEDIA:START -->", "<!-- MEDIA:END -->", "/* BUSINESS:START */", "/* BUSINESS:END */",
                       "<!--PAYLOAD_START-->", "<!--PAYLOAD_END-->", "{{TITLE}}", "{{VERSION}}", "{{DATE}}", "{{AUTHOR}}", "{{SIZE_INFO}}", "window.__report", "HOOKS"]:
            self.assertIn(needle, SKEL, needle)
        for tag in ['<header class="hd" hidden>', "<main hidden>", '<footer class="ft" hidden>', 'class="tabbar" id="tabbar"', 'class="drawer" id="drawer"']:
            self.assertIn(tag, SKEL, tag)
        self.assertIn("hidden>", SKEL[SKEL.index('class="drawer"'):SKEL.index('class="drawer"') + 80])

    def test_no_business_residue(self):
        for word in ["修水", "虬津", "靖安", "永修", "潦河", "2024 年汛期"]:
            self.assertNotIn(word, SKEL, word)


class SkeletonBuildTest(unittest.TestCase):
    def test_builds_without_media_and_geo(self):
        html = built()
        self.assertIn("<title>骨架测试 · v0.1</title>", html)
        # 骨架页脚保留“在此写明”提醒 AI 填写来源，这是唯一允许的 ERROR；真实成果（如 examples）必须为 0
        self.assertEqual([i.code for i in c.check(html) if i.level == "ERROR" and i.code != "PLACEHOLDER_TEXT"], [])
        self.assertIn("PLACEHOLDER_TEXT", {i.code for i in c.check(html)})

    def test_payload_block_has_meta(self):
        html = built()
        m = re.search(r"<!--PAYLOAD_START-->(.*?)<!--PAYLOAD_END-->", html, re.S)
        data = json.loads(re.search(r"<script[^>]*>(.*)</script>", m.group(1), re.S).group(1))
        self.assertEqual(data["meta"]["title"], "骨架测试"); self.assertEqual(data["items"], [1, 2, 3])

    @unittest.skipUnless(HAS_PW, "playwright 未安装")
    def test_verify_passes(self):
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d) / "x.html"; p.write_text(built(), "utf-8")
            fails = v.verify(p, pathlib.Path(d) / "shots")
        self.assertEqual(fails, [])


if __name__ == "__main__":
    unittest.main()


class SkeletonHardeningTest(unittest.TestCase):
    """审查 P1-2/4/5/6/7/8/10"""
    def test_static_rules(self):
        self.assertEqual(SKEL.count("esc(v.label)"), 2, "桌面与手机分支的 label 都要转义")
        for needle in ["beforeprint", "文件已损坏", ".btn.sm{min-height:44px", ".leaflet-bar a{", "初始化失败", "ensureMediaFor"]:
            self.assertIn(needle, SKEL, needle)
        self.assertNotIn("id === 'media'", SKEL, "媒体解码不应绑死 media 视图 id")
        for gone in ["copyText", "legacyCopy", "csvText", "csvCell", "function download(", "appHint", "#wx-hint"]:
            self.assertNotIn(gone, SKEL, f"数据导出已按用户决定移除，骨架不应再含 {gone}")
        self.assertIn("任意浏览器", SKEL, "预览提醒不应把支持范围写成几个指定浏览器")
        self.assertNotIn("（Chrome / Safari）", SKILL_MD, "提醒文案措辞")

    def _variant(self, d):
        """骨架变体：加一个不叫 media 的视图 pic，其 HOOKS 抛错；另一个视图 ok 放图片。"""
        t = SKEL.replace("var VIEWS = [{ id: 'overview', label: '总览' }];",
                         "var VIEWS = [{ id: 'overview', label: '总览' }, { id: 'pic', label: '图片' }, { id: 'bad', label: '坏' }];")
        t = t.replace("  var MEDIA_SRC = {};", "  var MEDIA_SRC = { 'img-x': { sel: '#pic1', type: 'image/webp' } };\n  HOOKS.pic = function () { $('#pic1').src = b64blob('img-x', 'image/webp'); };\n  HOOKS.bad = function () { throw new Error('boom-in-hook'); };")
        t = t.replace("<!-- VIEWS:END -->", '<section class="view" id="view-pic"><div class="card"><img id="pic1" alt=""></div></section><section class="view" id="view-bad"><div class="card" id="bad-card">x</div></section>\n<!-- VIEWS:END -->')
        html = b.build(t, {"a": 1}, None, {"img-x": str(FX / "dot.webp")}, META, ROOT / "vendor")
        p = pathlib.Path(d) / "v.html"; p.write_text(html, "utf-8"); return p

    @unittest.skipUnless(HAS_PW, "playwright 未安装")
    def test_media_decodes_in_non_media_view_and_frees_text(self):
        from playwright.sync_api import sync_playwright
        with tempfile.TemporaryDirectory() as d:
            p = self._variant(d)
            with sync_playwright() as pw:
                br = pw.chromium.launch(channel="msedge"); pg = br.new_page(viewport={"width": 1280, "height": 900})
                pg.goto(p.resolve().as_uri()); pg.wait_for_load_state("load")
                self.assertFalse(pg.evaluate("document.getElementById('img-x').textContent.length === 0"), "尚未进入视图，媒体不应解码")
                pg.evaluate("__report.showView('pic')"); pg.wait_for_timeout(300)
                self.assertTrue(pg.evaluate("document.getElementById('pic1').src.startsWith('blob:')"), "非 media 视图里的图片应被解码")
                self.assertEqual(pg.evaluate("document.getElementById('img-x').textContent.length"), 0, "解码后应清空 base64 文本")
                br.close()

    @unittest.skipUnless(HAS_PW, "playwright 未安装")
    def test_hook_error_is_visible_and_fallback_stays_hidden(self):
        from playwright.sync_api import sync_playwright
        with tempfile.TemporaryDirectory() as d:
            p = self._variant(d)
            with sync_playwright() as pw:
                br = pw.chromium.launch(channel="msedge"); pg = br.new_page(viewport={"width": 1280, "height": 900})
                errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
                pg.goto(p.resolve().as_uri()); pg.wait_for_load_state("load")
                pg.evaluate("__report.showView('bad')"); pg.wait_for_timeout(300)
                self.assertIn("boom-in-hook", pg.locator("#view-bad").inner_text())
                self.assertFalse(pg.locator("#fallback").is_visible(), "钩子出错不应翻出预览提醒")
                self.assertTrue(pg.evaluate("document.documentElement.classList.contains('js')"))
                self.assertFalse(any("boom" in e for e in errs), "钩子错误应被捕获，不冒泡为 pageerror")
                br.close()

    @unittest.skipUnless(HAS_PW, "playwright 未安装")
    def test_beforeprint_initializes_all_views(self):
        from playwright.sync_api import sync_playwright
        with tempfile.TemporaryDirectory() as d:
            p = self._variant(d)
            with sync_playwright() as pw:
                br = pw.chromium.launch(channel="msedge"); pg = br.new_page(viewport={"width": 1280, "height": 900})
                pg.goto(p.resolve().as_uri()); pg.wait_for_load_state("load")
                pg.evaluate("window.dispatchEvent(new Event('beforeprint'))"); pg.wait_for_timeout(300)
                self.assertTrue(pg.evaluate("document.getElementById('pic1').src.startsWith('blob:')"), "打印前应初始化所有视图")
                self.assertEqual(pg.evaluate("document.querySelector('.view.on').id"), "view-overview", "打印后应恢复原视图")
                br.close()

    @unittest.skipUnless(HAS_PW, "playwright 未安装")
    def test_touch_targets_at_least_44px_on_mobile(self):
        from playwright.sync_api import sync_playwright
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d) / "x.html"; p.write_text(built(), "utf-8")
            with sync_playwright() as pw:
                br = pw.chromium.launch(channel="msedge"); pg = br.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
                pg.goto(p.resolve().as_uri()); pg.wait_for_load_state("load")
                pg.evaluate("document.getElementById('wx-banner').hidden = false; __report.openDrawer('<p>x</p>')"); pg.wait_for_timeout(300)
                sizes = pg.evaluate("JSON.stringify(Array.from(document.querySelectorAll('.btn.sm, .tab')).filter(e => e.offsetParent !== null).map(e => { var r = e.getBoundingClientRect(); return [e.id || e.className, Math.round(r.width), Math.round(r.height)]; }))")
                br.close()
        for name, w, h in json.loads(sizes):
            self.assertGreaterEqual(w, 44, f"{name} 宽 {w}"); self.assertGreaterEqual(h, 44, f"{name} 高 {h}")


class SkeletonDemoTest(unittest.TestCase):
    def test_map_demo_uses_featureGroup_for_getBounds(self):
        import re
        demo = SKEL[SKEL.index("地图示范"):SKEL.index("示范：总览渲染")]
        self.assertNotRegex(demo, r"L\.layerGroup\(\)[^;]*;\s*", "示范里的矢量容器应为 featureGroup")
        self.assertIn("L.featureGroup()", demo, "getBounds 只在 featureGroup 上")
        block = SKEL[SKEL.index("  /* 地图示范"):SKEL.index("  */\n", SKEL.index("  /* 地图示范"))]
        self.assertNotIn("/*", block[len("  /* 地图示范"):], "示范块注释内不得再嵌 /*（会提前结束注释，把示范代码变成真代码）")


class PrintRealPathTest(unittest.TestCase):
    """MiniMax 实测：真实打印时 beforeprint 触发时 print media 仍为 false、非当前视图 display:none，
    地图/图表在 0 宽容器里初始化 → 打印出来是空白。"""
    def test_beforeprint_forces_views_visible_before_hooks(self):
        import re
        h = SKEL[SKEL.index("window.addEventListener('beforeprint'"):SKEL.index("window.addEventListener('afterprint'")]
        self.assertIn("printing", h, "beforeprint 里要给 body 加 printing 类强制显示全部视图")
        self.assertRegex(h, r"offsetHeight|requestAnimationFrame|getComputedStyle", "加类后要强制回流再初始化，否则量到 0")
        self.assertIn(".printing .view{display:block!important}", SKEL, "需要 .printing .view{display:block!important} 规则（写在 @media print 之外）")
        rule_at = SKEL.index(".printing .view{display:block!important}")
        self.assertLess(rule_at, SKEL.rindex("</style>"), "规则必须在样式表里")
        self.assertNotIn("@media print{.printing .view", SKEL, "不能只写在 @media print 里：beforeprint 时 print media 还没生效")

    @unittest.skipUnless(HAS_PW, "playwright 未安装")
    def test_beforeprint_yields_sized_canvases(self):
        """只访问过总览就打印：地图与图表必须已经初始化出有尺寸的画布（真实打印路径）。"""
        from playwright.sync_api import sync_playwright
        from test_example import rebuild
        html, name = rebuild()
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d) / name; p.write_text(html, "utf-8")
            with sync_playwright() as pw:
                br = pw.chromium.launch(channel="msedge"); pg = br.new_page(viewport={"width": 1280, "height": 900})
                pg.goto(p.resolve().as_uri()); pg.wait_for_load_state("load"); pg.wait_for_timeout(600)
                pg.evaluate("window.dispatchEvent(new Event('beforeprint'))"); pg.wait_for_timeout(700)
                info = pg.evaluate("""JSON.stringify(Array.from(document.querySelectorAll('.view')).map(v => [v.id,
                    getComputedStyle(v).display,
                    (v.querySelector('canvas') || {clientWidth: 0}).clientWidth,
                    (v.querySelector('.leaflet-container') || {clientWidth: 0}).clientWidth]))""")
                body_cls = pg.evaluate("document.body.className")
                pg.evaluate("window.dispatchEvent(new Event('afterprint'))"); pg.wait_for_timeout(300)
                after = pg.evaluate("document.body.className")
                br.close()
        self.assertIn("printing", body_cls, "打印期间 body 应带 printing 类")
        self.assertNotIn("printing", after, "打印结束应移除 printing")
        rows = json.loads(info)
        for vid, disp, cw, mw in rows:
            self.assertEqual(disp, "block", f"{vid} 打印时应可见（beforeprint 时 print media 还没生效）")
        chart = [r for r in rows if r[0] == "view-chart"][0]
        mapa = [r for r in rows if r[0] == "view-map"][0]
        self.assertGreater(chart[2], 50, f"图表画布宽度应为正: {chart}")
        self.assertGreater(mapa[3], 50, f"地图容器宽度应为正: {mapa}")


