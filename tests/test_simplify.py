# -*- coding: utf-8 -*-
"""simplify_geojson：Douglas-Peucker 简化、坐标精度、CLI。"""
import json, math, pathlib, subprocess, sys, tempfile, unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "simplify_geojson.py"
sys.path.insert(0, str(ROOT / "scripts"))
import simplify_geojson as sg  # noqa: E402


def sine_line(n=200):
    return [[115.0 + i * 0.001, 29.0 + 0.01 * math.sin(i / 7.0)] for i in range(n)]


class SimplifyTest(unittest.TestCase):
    def test_collinear_points_removed_endpoints_kept(self):
        out = sg.simplify([(0, 0), (1, 0.0001), (2, 0), (3, 0)], 0.001)
        self.assertEqual(out, [(0, 0), (3, 0)])

    def test_point_far_from_chord_is_kept(self):
        out = sg.simplify([(0, 0), (1, 1), (2, 0)], 0.001)
        self.assertEqual(out, [(0, 0), (1, 1), (2, 0)])

    def test_round_coords_rounds_only_first_two_components(self):
        self.assertEqual(sg.round_coords([[1.23456789, 2.0, 7.123456]], 5), [[1.23457, 2.0, 7.123456]])

    def test_round_coords_recurses_into_feature_geometry(self):
        gj = {"type": "Feature", "geometry": {"type": "LineString", "coordinates": [[1.23456789, 2.0]]}, "properties": {"a": 1.23456789}}
        out = sg.round_coords(gj, 5)
        self.assertEqual(out["geometry"]["coordinates"], [[1.23457, 2.0]])
        self.assertEqual(out["properties"]["a"], 1.23456789, "属性值不应被改动")


class CliTest(unittest.TestCase):
    def test_cli_reduces_points_and_output_is_valid_geojson(self):
        gj = {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"name": "t"}, "geometry": {"type": "LineString", "coordinates": sine_line()}}]}
        with tempfile.TemporaryDirectory() as d:
            src, dst = pathlib.Path(d) / "a.geojson", pathlib.Path(d) / "b.geojson"
            src.write_text(json.dumps(gj), "utf-8")
            r = subprocess.run([sys.executable, str(SCRIPT), "--in", str(src), "--out", str(dst), "--tolerance", "0.005", "--precision", "5"], capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(r.returncode, 0, r.stderr)
            out = json.loads(dst.read_text("utf-8"))
            n_in = len(gj["features"][0]["geometry"]["coordinates"])
            n_out = len(out["features"][0]["geometry"]["coordinates"])
            self.assertLess(n_out, n_in)
            self.assertEqual(out["features"][0]["geometry"]["coordinates"][0], [115.0, 29.0])
            self.assertIn(f"{n_out}", r.stdout)


if __name__ == "__main__":
    unittest.main()


class GeometryTypesTest(unittest.TestCase):
    def fc(self, geom):
        return {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {}, "geometry": geom}]}

    def test_point_only_rounds(self):
        out = sg.process(self.fc({"type": "Point", "coordinates": [115.123456789, 29.0]}), 0.001, 5)
        self.assertEqual(out["features"][0]["geometry"]["coordinates"], [115.12346, 29.0])

    def test_multipoint(self):
        out = sg.process(self.fc({"type": "MultiPoint", "coordinates": [[1.23456789, 2.0], [3.0, 4.56789123]]}), 0.001, 5)
        self.assertEqual(out["features"][0]["geometry"]["coordinates"], [[1.23457, 2.0], [3.0, 4.56789]])

    def test_polygon_ring_is_simplified(self):
        ring = [[0, 0]] + [[i, 0.0001 * (1 if i % 2 else -1)] for i in range(1, 20)] + [[20, 0], [10, 10], [0, 0]]   # 带抖动的四边形环
        out = sg.process(self.fc({"type": "Polygon", "coordinates": [ring]}), 0.001, 5)
        r = out["features"][0]["geometry"]["coordinates"][0]
        self.assertLess(len(r), len(ring)); self.assertEqual(r[0][:2], r[-1][:2]); self.assertEqual(len(r), 4)

    def test_geometry_collection_recurses(self):
        gc = {"type": "GeometryCollection", "geometries": [{"type": "Point", "coordinates": [1.23456789, 2.0]},
                                                           {"type": "LineString", "coordinates": [[0, 0], [1, 0.0001], [2, 0]]}]}
        out = sg.process(self.fc(gc), 0.001, 5)
        g = out["features"][0]["geometry"]["geometries"]
        self.assertEqual(g[0]["coordinates"], [1.23457, 2.0]); self.assertEqual(g[1]["coordinates"], [[0, 0], [2, 0]])


class SimplifyCorrectnessTest(unittest.TestCase):
    """P0-4：附加维度按保留索引取；环简化不得产生非法几何。"""
    def test_extra_dimensions_follow_kept_points(self):
        out = sg._simplify_line([[0, 0, 100], [1, 0.0001, 200], [2, 0, 300], [3, 0, 400]], 0.001, 5)
        self.assertEqual(out, [[0, 0, 100], [3, 0, 400]])

    def test_simplify_indices_kept(self):
        idx = sg.simplify_indices([(0, 0), (1, 0.0001), (2, 0), (3, 0)], 0.001)
        self.assertEqual(idx, [0, 3])
        self.assertEqual(sg.simplify([(0, 0), (1, 0.0001), (2, 0), (3, 0)], 0.001), [(0, 0), (3, 0)])

    def test_small_ring_falls_back_to_original(self):
        ring = [[0, 0], [0.001, 0], [0.001, 0.001], [0, 0.001], [0, 0]]
        out = sg.process({"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [ring]}}, 0.0008, 5)
        self.assertEqual(out["geometry"]["coordinates"][0], ring)

    def test_large_ring_is_simplified_and_closed(self):
        ring = [[0, 0]] + [[i * 0.01, 0.0005] for i in range(1, 50)] + [[0.5, 0], [0.5, 0.5], [0, 0.5], [0, 0]]
        out = sg.process({"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [ring]}}, 0.001, 5)
        r = out["geometry"]["coordinates"][0]
        self.assertLess(len(r), len(ring)); self.assertEqual(r[0], r[-1]); self.assertGreaterEqual(len(r), 4)


class ExtentSanityTest(unittest.TestCase):
    """坐标顺序/坐标系明显不对时要报警（GitHub 上公开的审阅也提过这一点）。"""
    def test_china_extent_ok(self):
        self.assertEqual(sg.extent_problems(sg.process({"type": "Point", "coordinates": [115.0, 29.0]}, 0.0008, 5)["coordinates"] and {"type": "Point", "coordinates": [115.0, 29.0]}), [])

    def test_swapped_lng_lat_is_flagged(self):
        p = sg.extent_problems({"type": "Point", "coordinates": [29.0, 115.0]})
        self.assertTrue(p, "纬度 115 / 经度 29 明显是顺序反了")

    def test_outside_china_is_flagged(self):
        self.assertTrue(sg.extent_problems({"type": "Point", "coordinates": [-0.12, 51.5]}), "伦敦坐标不在中国范围")

    def test_collection_points_counted(self):
        fc = {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {}, "geometry": {"type": "Point", "coordinates": [115.0, 29.0]}},
                                                          {"type": "Feature", "properties": {}, "geometry": {"type": "Point", "coordinates": [29.0, 115.0]}}]}
        probs = sg.extent_problems(fc)
        self.assertEqual(len(probs), 1)
        self.assertIn("29", probs[0])
