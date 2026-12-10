# -*- coding: utf-8 -*-
"""check_single_html：静态自检的每一项都能抓到对应坏样本。"""
import pathlib, re, sys, unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
FX = ROOT / "tests" / "fixtures"
sys.path.insert(0, str(ROOT / "scripts"))
import build_single_html as b  # noqa: E402
import check_single_html as c  # noqa: E402

META = {"title": "测试成果", "version": "0.1", "date": "2026-12-08", "author": "陈鋆"}


def good_html() -> str:
    return b.build((FX / "mini_template.html").read_text("utf-8"), {"a": 1}, None, {"img-map": str(FX / "dot.webp")}, META, ROOT / "vendor")


def codes(issues): return {i.code for i in issues}


class GoodSampleTest(unittest.TestCase):
    def test_fixture_build_has_no_errors(self):
        issues = c.check(good_html())
        self.assertEqual([i for i in issues if i.level == "ERROR"], [])

    def test_example_product_has_no_errors(self):
        from test_example import rebuild
        html, _ = rebuild()
        self.assertEqual([i for i in c.check(html) if i.level == "ERROR"], [])


class BadSampleTest(unittest.TestCase):
    def assertCode(self, html, code, **kw):
        self.assertIn(code, codes(c.check(html, **kw)), f"应报 {code}，实得 {codes(c.check(html, **kw))}")

    def test_external_script_src(self):
        self.assertCode(good_html().replace("</body>", '<script src="https://cdn.example.com/a.js"></script></body>'), "EXT_LINK")

    def test_external_img_src(self):
        self.assertCode(good_html().replace("</body>", '<img src="https://example.com/x.png"></body>'), "EXT_LINK")

    def test_missing_csp(self):
        self.assertCode(re.sub(r'<meta http-equiv="Content-Security-Policy"[^>]*>', "", good_html()), "NO_CSP")

    def test_csp_without_connect_none(self):
        self.assertCode(good_html().replace("connect-src 'none'", "connect-src *"), "CSP_CONNECT")

    def test_missing_viewport(self):
        self.assertCode(re.sub(r'<meta name="viewport"[^>]*>', "", good_html()), "NO_VIEWPORT")

    def test_missing_author_meta(self):
        self.assertCode(good_html().replace('data-meta="author"', 'data-x="author"'), "NO_META")

    def test_video_data_uri(self):
        self.assertCode(good_html().replace("</body>", '<video src="data:video/mp4;base64,AAAA"></video></body>'), "VIDEO_DATA_URI")

    def test_video_without_playsinline(self):
        self.assertCode(good_html().replace("</body>", '<video controls src="blob:x"></video></body>'), "NO_PLAYSINLINE")

    def test_lookbehind_in_business_script(self):
        self.assertCode(good_html().replace("Object.keys(P)", "(\"a\").replace(/(?<=x)y/, \"\") && Object.keys(P)"), "LOOKBEHIND")

    def test_es2020_syntax_in_business_script(self):
        self.assertCode(good_html().replace("Object.keys(P)", "(P.a)?.b && Object.keys(P)"), "SYNTAX_ES2020")

    def test_dvh_without_vh_fallback(self):
        self.assertCode(good_html().replace("sans-serif}", "sans-serif;height:100dvh}").replace("100vh", "100px"), "DVH_ONLY")

    def test_leftover_placeholder(self):
        self.assertCode(good_html().replace("</body>", "<p>{{X}}</p></body>"), "PLACEHOLDER")

    def test_file_size_limit(self):
        self.assertCode(good_html(), "SIZE_FILE", max_file_mb=0.001)

    def test_video_size_limit(self):
        html = good_html().replace("</body>", '<script type="application/base64" id="v-demo" data-mime="video/mp4">QUJD</script></body>')
        self.assertCode(html, "SIZE_VIDEO", max_video_mb=0.000001)

    def test_shell_not_hidden(self):
        self.assertCode(good_html().replace('<header class="hd" hidden>', '<header class="hd">'), "NO_HIDDEN_SHELL")


if __name__ == "__main__":
    unittest.main()


class CommentToleranceTest(unittest.TestCase):
    def test_es2020_tokens_inside_comments_are_ignored(self):
        issues = c.check(good_html().replace("Object.keys(P)", "Object.keys(P); /* 说明：不用 ?. 与 ?? */"))
        self.assertNotIn("SYNTAX_ES2020", codes(issues))


class ScopeTest(unittest.TestCase):
    def test_header_inside_view_is_not_flagged(self):
        html = good_html().replace('<section class="view on" id="view-overview">', '<section class="view on" id="view-overview"><div class="card"><header><h2>小标题</h2></header></div>')
        self.assertNotIn("NO_HIDDEN_SHELL", codes(c.check(html)))

    def test_missing_title_is_flagged(self):
        self.assertIn("NO_META", codes(c.check(re.sub(r"<title>.*?</title>", "", good_html()))))

    def test_lookbehind_in_comment_not_flagged(self):
        issues = c.check(good_html().replace("Object.keys(P)", "Object.keys(P); // 不要写 (?<=x) 这种 lookbehind"))
        self.assertNotIn("LOOKBEHIND", codes(issues))


class LexerScanTest(unittest.TestCase):
    """P0-3：语法基线扫描要能在字符串/模板/正则/注释共存的代码里正确识别 ES2020 记号。"""
    def build_with(self, inject):
        return b.build((FX / "mini_template.html").read_text("utf-8").replace("Object.keys(P)", inject + "Object.keys(P)"), {"a": 1}, None, {}, META, ROOT / "vendor")
        return b.build((FX / "mini_template.html").read_text("utf-8").replace("Object.keys(P)", inject + "Object.keys(P)"), PAY, None, {}, META, ROOT / "vendor")

    def test_string_with_double_slash_does_not_hide_optional_chaining(self):
        self.assertIn("SYNTAX_ES2020", codes(c.check(self.build_with("var u = 'a//b'; (P.a)?.b; "))))

    def test_regex_literal_question_dot_is_not_flagged(self):
        self.assertNotIn("SYNTAX_ES2020", codes(c.check(self.build_with("var r = /a?.b/; "))))

    def test_template_literal_question_dot_is_not_flagged(self):
        self.assertNotIn("SYNTAX_ES2020", codes(c.check(self.build_with("var t = `x ?.y`; "))))

    def test_division_then_comment_is_handled(self):
        self.assertNotIn("SYNTAX_ES2020", codes(c.check(self.build_with("var q = P.a / 2; // 这里 ?. 和 ?? 只是注释 "))))

    def test_regex_with_slash_in_class_and_flag(self):
        self.assertIn("SYNTAX_ES2020", codes(c.check(self.build_with("var r = /[a\\/b]+/.test(s); (P.a)?.b; "))))


class MetaContentTest(unittest.TestCase):
    """P0-5：空作者与占位文案不能过检。"""
    def test_empty_author_is_flagged(self):
        html = good_html().replace('data-meta="author">陈鋆<', 'data-meta="author"><')
        self.assertIn("NONEMPTY_META", codes(c.check(html)))

    def test_placeholder_source_text_is_flagged(self):
        html = good_html().replace("</footer>", "<div>数据来源：在此写明。</div></footer>")
        self.assertIn("PLACEHOLDER_TEXT", codes(c.check(html)))


class LibInjectionTest(unittest.TestCase):
    """P1-9：业务脚本引用了库但产物没注入 → ERROR。"""
    def test_echarts_used_but_missing(self):
        html = good_html().replace("Object.keys(P)", "var c = echarts.init(document.body); Object.keys(P)")
        head = (ROOT / "vendor" / "echarts" / "echarts.min.js").read_text("utf-8")[:60]
        html = re.sub(r"<script>(?:(?!</script>).)*?" + re.escape(head) + r"(?:(?!</script>).)*?</script>", "", html, count=1, flags=re.S)
        self.assertNotIn(c._fingerprint("echarts/echarts.min.js"), re.sub(r"\s+", "", html), "未能移除 ECharts 库块")
        self.assertIn("LIB_MISSING", codes(c.check(html)))


class LeafletPitfallTest(unittest.TestCase):
    """hermes 实测踩坑：L.layerGroup 没有 getBounds（只有 featureGroup 有），照抄会整图空白。"""
    def test_layergroup_getbounds_is_warned(self):
        html = good_html().replace("Object.keys(P)", "var v = L.layerGroup(); var m = L.map(document.body); m.fitBounds(v.getBounds()); Object.keys(P)")
        self.assertIn("LAYERGROUP_BOUNDS", codes(c.check(html)))

    def test_featuregroup_getbounds_is_fine(self):
        html = good_html().replace("Object.keys(P)", "var v = L.featureGroup([L.circleMarker([29,115])]); var m = L.map(document.body); m.fitBounds(v.getBounds()); Object.keys(P)")
        self.assertNotIn("LAYERGROUP_BOUNDS", codes(c.check(html)))


class GcjGuardTest(unittest.TestCase):
    """给矢量入口加护栏：叠到高德底图的几何必须经过 toGCJ/wgs2gcj。"""
    def build_with(self, inject):
        return b.build((FX / "mini_template.html").read_text("utf-8").replace("Object.keys(P)", inject + "Object.keys(P)"), {"a": 1}, None, {}, META, ROOT / "vendor")

    def test_raw_geojson_is_warned(self):
        self.assertIn("GCJ_RAW_GEOMETRY", codes(c.check(self.build_with("L.geoJSON(P.geo, {}); "))))

    def test_converted_geojson_is_fine(self):
        self.assertNotIn("GCJ_RAW_GEOMETRY", codes(c.check(self.build_with("L.geoJSON(toGCJ(P.geo), {}); "))))

    def test_raw_polygon_and_polyline_warned(self):
        for call in ["L.polygon(pts).addTo(m); ", "L.polyline(pts).addTo(m); "]:
            self.assertIn("GCJ_RAW_GEOMETRY", codes(c.check(self.build_with(call))), call)

    def test_converted_polygon_is_fine(self):
        self.assertNotIn("GCJ_RAW_GEOMETRY", codes(c.check(self.build_with("L.polygon(toGCJ(pts)).addTo(m); "))))

    def test_warning_names_the_line(self):
        msg = [i for i in c.check(self.build_with("L.geoJSON(rawFeat, {}); ")) if i.code == "GCJ_RAW_GEOMETRY"][0].message
        self.assertIn("rawFeat", msg)
