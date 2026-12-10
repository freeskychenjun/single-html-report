# -*- coding: utf-8 -*-
"""examples/xiushui：按 README 一条命令重建，过静态与动态检查；SKILL.md 章节齐全。"""
import os
import pathlib, re, subprocess, sys, tempfile, unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
EX = ROOT / "examples" / "xiushui"
sys.path.insert(0, str(ROOT / "scripts"))
try:
    import playwright  # noqa: F401
    HAS_PW = True
except Exception:
    HAS_PW = False
if not HAS_PW and os.environ.get("SHT_REQUIRE_BROWSER") == "1":
    raise RuntimeError("SHT_REQUIRE_BROWSER=1 但 playwright 不可用——浏览器测试不允许静默跳过")
import check_single_html as c  # noqa: E402
import verify_single_html as v  # noqa: E402


def rebuild() -> pathlib.Path:
    readme = (EX / "README.md").read_text("utf-8")
    cmd = next(l for l in readme.splitlines() if "build_single_html.py" in l).lstrip("$ ").strip()
    cmd = re.sub(r"--out\s+\S+", "", cmd).strip()
    with tempfile.TemporaryDirectory() as d:
        r = subprocess.run(cmd + f" --out {d}", shell=True, cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 0, r.stderr or r.stdout
        out = next(pathlib.Path(d).glob("*.html"))
        return out.read_text("utf-8"), out.name


class ExampleTest(unittest.TestCase):
    def test_rebuild_check_verify(self):
        html, name = rebuild()
        self.assertRegex(name, r"^修水水系成果示例_v0\.6_\d{8}\.html$")
        self.assertEqual([i for i in c.check(html) if i.level == "ERROR"], [])
        if HAS_PW:
            with tempfile.TemporaryDirectory() as d:
                p = pathlib.Path(d) / name; p.write_text(html, "utf-8")
                self.assertEqual(v.verify(p, pathlib.Path(d) / "shots"), [])
                self.assertTrue((pathlib.Path(d) / "shots" / "contact-sheet.jpg").exists(), "verify 结束后应有拼图")


class GeneratedTemplateTest(unittest.TestCase):
    def test_committed_template_equals_regeneration_from_skeleton(self):
        """示例模板必须由骨架生成，不得手改——否则外壳会在示例里分叉（审查 P0-1）。"""
        with tempfile.TemporaryDirectory() as d:
            out = pathlib.Path(d) / "template.html"
            r = subprocess.run([sys.executable, str(EX / "make_template.py"), "--out", str(out)], capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(out.read_bytes(), (EX / "template.html").read_bytes(), "template.html 与骨架生成结果不一致：请运行 python examples/xiushui/make_template.py")
        t = (EX / "template.html").read_text("utf-8")
        self.assertNotIn("arcgisonline", t); self.assertIn("__booted", t)
        for gone in ["copy-csv", "exp-csv", "wx-hint", "csvText"]:
            self.assertNotIn(gone, t, f"示例不应再含导出功能 {gone}")


class SkillMdTest(unittest.TestCase):
    def test_frontmatter_and_sections(self):
        md = (ROOT / "SKILL.md").read_text("utf-8")
        self.assertTrue(md.startswith("---\n"), "缺少 frontmatter")
        self.assertIn("name: single-html-report", md.split("---")[1])
        self.assertIn("description:", md.split("---")[1])
        for h in ["工作流", "手机适配清单", "更新", "checklist", "预览模式", "HOOKS", "MEDIA_SRC", "底图只有高德", "toGCJ", "GCJ-02", "按需求裁剪", "拼图", "最多 2 轮"]:
            self.assertIn(h, md, h)


if __name__ == "__main__":
    unittest.main()


class DataChainGuidanceTest(unittest.TestCase):
    """数据链路：坐标系来源确认、tolerance 按比例尺——规范里必须有可执行的指引。"""
    def test_skill_documents_coordinate_source_confirmation(self):
        md = (ROOT / "SKILL.md").read_text("utf-8")
        for needle in ["坐标来源", "GCJ-02", "BD-09", "不要再转", "tolerance", "z13", "抽查"]:
            self.assertIn(needle, md, needle)

    def test_skill_gives_tolerance_by_scale(self):
        md = (ROOT / "SKILL.md").read_text("utf-8")
        for needle in ["0.0008", "0.0002", "0.00005", "z13", "比例尺"]:
            self.assertIn(needle, md, needle)
