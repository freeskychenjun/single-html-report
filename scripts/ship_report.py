#!/usr/bin/env python3
"""一条命令把成果发出去：组装 → 静态自检 → 浏览器验证 → 汇总报告。

目的：把 SKILL.md 里「build / check / verify」三条命令合成一次调用，
浏览器只启动一次，出错时直接给可执行的修复建议，而不是一串 FAIL。

用法（与 build_single_html.py 的参数保持一致）：

    python scripts/ship_report.py --template templates/skeleton.html \\
        --payload data/payload.json --geo data/rivers.geojson \\
        --title "修水水系成果" --version 1.0 --out dist/

    # 迭代微调：只跑桌面 + 手机，约 4 s
    python scripts/ship_report.py ... --fast

    # 只要组装 + 自检，不开浏览器
    python scripts/ship_report.py ... --no-verify

    # 更新既有产物（只换 PAYLOAD 并递增版本）
    python scripts/ship_report.py --update dist/xxx_v1.0_20261212.html \\
        --payload data/payload.json --out dist/

    # 机器可读
    python scripts/ship_report.py ... --json

退出码：0 全通过 / 1 有 ERROR 或验证失败 / 2 环境缺 Edge（跳过验证）。
"""
from __future__ import annotations

import argparse
import datetime
import json
import pathlib
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

import build_single_html as B          # noqa: E402
import check_single_html as C          # noqa: E402
import gen_views as G                  # noqa: E402

# 验证失败 → 人话建议。命中第一条即用。
HINTS = [
    ("红卡", "业务钩子抛错了：看控制台报错，九成是 PAYLOAD 字段缺失（媒体忘了 --media、geo 忘了 --geo）"),
    ("hook", "业务钩子抛错了：看控制台报错，九成是 PAYLOAD 字段缺失（媒体忘了 --media、geo 忘了 --geo）"),
    ("表格", "表格没有数据行：检查 PAYLOAD 里该视图的 rows 是否为空、字段名是否拼错"),
    ("leaflet", "地图容器里没有 Leaflet 图层：geo 为空或视图 id 不是 map，数据要交给 HOOKS.map 里的 L.geoJSON"),
    ("canvas", "图表画布 0 尺寸 / 未初始化：容器隐藏时不能 init，首次显示再调用 echarts.init"),
    ("触控", "手机端点按目标小于 44px：给按钮加 min-height:44px + padding"),
    ("44", "手机端点按目标小于 44px：给按钮加 min-height:44px + padding"),
    ("溢出", "出现横向滚动：表格套一层 overflow-x:auto，长串加 word-break，别给 body 定死宽度"),
    ("受限", "受限 UA 分支异常：检查 #wx-name / #wx-banner 是否按 UA 显隐"),
    ("抽屉", "抽屉异常：openDrawer/closeDrawer 未定义，或返回键没绑定"),
    ("fallback", "进了兜底页：JS 抛错会触发启动守卫，先看控制台第一条错误"),
    ("打印", "打印时视图空白：beforeprint 里先加 printing 类强制回流，再初始化地图图表"),
    ("视频", "视频异常：data URI 视频要带 playsinline + muted，且不超过 15 MB"),
    ("nojs", "无 JS 时外壳可见：外壳默认必须 display:none，由脚本打开"),
    ("SKIP", "环境里没有 Edge/Playwright：装 playwright 后重跑，或加 --no-verify 先交付"),
]


def hint_for(fail: str) -> str:
    for key, text in HINTS:
        if key in fail:
            return text
    return "看对应上下文截图 + 控制台，先修第一条报错"


# --------------------------------------------------------------------------- 常驻验证服务
# 冷启一次要 2.7 s（Edge）+ 2.5 s（首次解析 1.7 MB 里的 ECharts），这两笔每个进程都要重付一遍。
# `--serve` 把浏览器和已解析的页面留在内存里，后续每次验证只花 ~2.5 s（≈12×）。
# 协议：一行 JSON 请求 → 一行 JSON 响应。

def _client(port: int, req: dict, timeout: float = 180.0) -> dict:
    import socket
    with socket.create_connection(("127.0.0.1", port), timeout=3.0) as s:
        s.sendall((json.dumps(req, ensure_ascii=False) + "\n").encode("utf-8"))
        s.settimeout(timeout)
        buf = b""
        while not buf.endswith(b"\n"):
            chunk = s.recv(65536)
            if not chunk:
                break
            buf += chunk
    return json.loads(buf.decode("utf-8") or "{}")


def _serve(port: int, idle: float) -> int:
    import socket
    import verify_single_html as V
    print(f"验证服务：127.0.0.1:{port}（空闲 {idle:.0f}s 自动退出；Ctrl+C 结束）", flush=True)
    V.get_session()          # 预热：Edge 启动 + 首次解析都在这里付掉
    print("浏览器已预热，等任务…", flush=True)
    srv = socket.socket()
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", port))
    srv.listen(4)
    srv.settimeout(idle)
    try:
        while True:
            try:
                conn, _ = srv.accept()
            except socket.timeout:
                print("空闲超时，退出。", flush=True)
                break
            with conn:
                try:
                    line = conn.makefile("r", encoding="utf-8").readline()
                    req = json.loads(line or "{}")
                except Exception:
                    continue
                if req.get("stop"):
                    conn.sendall(b'{"ok": true}\n')
                    break
                t = time.perf_counter()
                try:
                    fails = V.verify(pathlib.Path(req["file"]), pathlib.Path(req["shots"]),
                                     mode=req.get("mode", "full"))
                    resp = {"failures": fails, "warnings": V.LAST_REPORT.get("warnings", []),
                            "timings": V.LAST_REPORT.get("timings", {}),
                            "boot_s": V.LAST_REPORT.get("boot_s", 0.0),
                            "sheet_s": V.LAST_REPORT.get("sheet_s", 0.0),
                            "elapsed_s": round(time.perf_counter() - t, 2)}
                except Exception as e:      # noqa: BLE001 - 单次失败不拖垮服务
                    resp = {"error": f"{type(e).__name__}: {e}"}
                conn.sendall((json.dumps(resp, ensure_ascii=False) + "\n").encode("utf-8"))
    finally:
        srv.close()
        V.close_session()
    return 0


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="一条命令：组装 + 自检 + 验证 + 报告")
    ap.add_argument("--template", default=str(ROOT / "templates" / "skeleton.html"))
    ap.add_argument("--payload")
    ap.add_argument("--geo")
    ap.add_argument("--media", action="append", default=[], help="id=path，可多次")
    ap.add_argument("--spec", help="views.json：声明式视图规格（自动生成模板，业务代码 0 行）")
    ap.add_argument("--footer", help="--spec 模式的页脚数据来源（默认取 views.json 的 footer）")
    ap.add_argument("--subtitle", help="--spec 模式的页头副标题")
    ap.add_argument("--title")
    ap.add_argument("--version", default="0.1")
    ap.add_argument("--author", default="")
    ap.add_argument("--date", default=datetime.date.today().isoformat())
    ap.add_argument("--out")
    ap.add_argument("--update")
    ap.add_argument("--bump", choices=["patch", "minor"], default="patch")
    ap.add_argument("--shots", help="截图目录（默认 <out>/shots/<文件名去掉扩展名>）")
    ap.add_argument("--fast", action="store_true", help="只跑桌面 + 手机（迭代用；交付前跑完整模式）")
    ap.add_argument("--no-verify", action="store_true")
    ap.add_argument("--serve", type=int, metavar="PORT", help="起常驻验证服务（浏览器与页面缓存留在内存，后续每次验证 ~2.5 s）")
    ap.add_argument("--idle", type=float, default=900, help="服务空闲多少秒自动退出（默认 900）")
    ap.add_argument("--use", type=int, metavar="PORT", help="把验证转给常驻服务（连不上就本地跑）")
    ap.add_argument("--stop", type=int, metavar="PORT", help="让常驻服务退出")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    if a.stop:
        try:
            print(_client(a.stop, {"stop": True}))
        except OSError as e:
            print(f"没有在跑的服务（{e}）")
        return 0
    if a.serve:
        return _serve(a.serve, a.idle)
    if not a.payload:
        print("缺少 --payload（--serve/--stop 之外都要传）")
        return 1
    if not a.out:
        print("缺少 --out（--serve/--stop 之外都要传）")
        return 1

    t_all = time.perf_counter()

    # 0) 规格模式：views.json → 生成模板（业务代码 0 行）---------------------------
    spec_info = None
    if a.spec:
        if a.update:
            print("--spec 与 --update 不能同时用（--update 换的是既有产物的数据块）")
            return 1
        spec_path = pathlib.Path(a.spec)
        gen_dir = pathlib.Path(a.out) / "_spec"
        try:
            spec_info = G.generate(spec_path, pathlib.Path(a.payload), gen_dir, footer=a.footer, subtitle=a.subtitle)
        except G.SpecError as e:
            print("views.json 校验失败：\n" + str(e))
            return 1
        spec = json.loads(spec_path.read_text("utf-8-sig"))
        a.template = str(gen_dir / "template.html")
        a.media = list(a.media) + [f"{m['id']}={m['path']}" for m in spec_info["media"]]
        if not a.title:
            a.title = spec.get("title")
        if not a.geo and spec.get("geo"):
            a.geo = str(spec_path.parent / spec["geo"])

    payload = json.loads(pathlib.Path(a.payload).read_text("utf-8"))
    geo = json.loads(pathlib.Path(a.geo).read_text("utf-8")) if a.geo else None
    media = {}
    for m in a.media:
        mid, _, path = m.partition("=")
        if mid in media:
            print(f"--media 的 id「{mid}」重复（一次构建里媒体块 id 必须唯一）")
            return 1
        media[mid] = path
    meta = {"title": a.title, "version": a.version, "date": a.date, "author": a.author}

    # 1) 组装 -----------------------------------------------------------------
    t = time.perf_counter()
    if a.update:
        html, ver, date = B.update_payload(pathlib.Path(a.update).read_text("utf-8"), payload, a.bump,
                                           datetime.date.today().isoformat(), geo)
        title = B.meta_of(html).get("title") or pathlib.Path(a.update).stem.split("_v")[0]
    else:
        html = B.build(pathlib.Path(a.template).read_text("utf-8"), payload, geo, media, meta, B.ROOT_VENDOR)
        title, ver, date = a.title, a.version, a.date
    if not title:
        print("组装失败：缺少 --title（更新模式会自动继承旧标题）")
        return 1
    out_path = B.write_out(html, title, ver, date, a.out)
    t_build = time.perf_counter() - t
    sizes = B.size_report(html)

    # 2) 静态自检 -------------------------------------------------------------
    t = time.perf_counter()
    issues = C.check(html, 30, 15)
    t_check = time.perf_counter() - t
    errs = [i for i in issues if i.level == "ERROR"]
    warns = [i for i in issues if i.level == "WARN"]

    # 3) 浏览器验证 -----------------------------------------------------------
    fails: list[str] = []
    vwarns: list[str] = []
    timing: dict = {}
    sheet = ""
    t_verify = 0.0
    boot_s = sheet_s = 0.0
    if a.no_verify:
        mode = "skip"
    else:
        mode = "fast" if a.fast else "full"
        shots = pathlib.Path(a.shots) if a.shots else pathlib.Path(a.out) / "shots" / out_path.stem
        t = time.perf_counter()
        resp = None
        if a.use:
            try:
                resp = _client(a.use, {"file": str(out_path), "shots": str(shots), "mode": mode})
            except OSError as e:
                print(f"  常驻服务连不上（{e}）→ 本次本地跑")
            if resp and resp.get("error"):
                fails = [f"验证服务异常: {resp['error']}"]
        if resp is None:
            import verify_single_html as V
            try:
                fails = V.verify(out_path, shots, mode=mode)
            except Exception as e:                  # noqa: BLE001 - 环境缺失/浏览器不可用
                fails = [f"SKIP: Edge 不可用: {e}"]
            resp = {"failures": fails, "warnings": V.LAST_REPORT.get("warnings", []),
                    "timings": V.LAST_REPORT.get("timings", {}),
                    "boot_s": V.LAST_REPORT.get("boot_s", 0.0),
                    "sheet_s": V.LAST_REPORT.get("sheet_s", 0.0)}
            if mode == "full":
                V.close_session()                   # 释放浏览器（kill + 短超时，实测 0.14 s）
        t_verify = time.perf_counter() - t
        fails = list(resp.get("failures") or fails)
        vwarns = list(resp.get("warnings") or [])
        timing = dict(resp.get("timings") or {})
        boot_s = 0.0 if a.use else float(resp.get("boot_s") or 0.0)
        sheet_s = float(resp.get("sheet_s") or 0.0)
        sheet = str(shots / "contact-sheet.jpg") if any(shots.glob("desktop-*.png")) else ""

    ok = not errs and not fails
    total = time.perf_counter() - t_all
    summary = {
        "file": str(out_path), "size_mb": round(out_path.stat().st_size / 1e6, 2),
        "sizes": sizes, "ok": ok, "mode": mode,
        "errors": [f"{i.code}: {i.message}" for i in errs],
        "warns": [f"{i.code}: {i.message}" for i in warns],
        "failures": fails, "layout_warnings": vwarns,
        "contact_sheet": sheet,
        "seconds": {"build": round(t_build, 2), "check": round(t_check, 2),
                    "verify": round(t_verify, 2), "total": round(total, 2)},
        "verify_timings": timing,
        "boot_s": boot_s,
        "sheet_s": sheet_s,
    }
    if spec_info:
        summary["spec"] = {"views": spec_info["views"], "blocks": spec_info["blocks"],
                           "generated": str(pathlib.Path(a.out) / "_spec")}
    if a.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0 if ok else (2 if any(f.startswith("SKIP") for f in fails) else 1)

    mark = "✓" if ok else "✗"
    print(f"{mark} {out_path.name}  {summary['size_mb']} MB   （{total:.1f} s：组装 {t_build:.1f} · 自检 {t_check:.1f} · 验证 {t_verify:.1f}）")
    if spec_info:
        print(f"  规格：{spec_info['views']} 个视图 / {spec_info['blocks']} 个块（生成物在 {pathlib.Path(a.out) / '_spec'}）")
    print(f"  体积：内联库 {sizes['lib_bytes']/1e6:.2f} MB · 数据 {sizes['payload_bytes']/1e3:.0f} KB · "
          f"媒体 {sizes['media_b64_bytes']/1e6:.2f} MB · 页面代码 {sizes['code_bytes']/1e3:.0f} KB")
    if errs:
        print(f"  自检 ERROR {len(errs)}：")
        for i in errs:
            print(f"    - {i.code}: {i.message}")
    if warns:
        print(f"  自检 WARN {len(warns)}：")
        for i in warns[:8]:
            print(f"    - {i.code}: {i.message}")
    if fails and fails[0].startswith("SKIP"):
        print(f"  验证跳过：{fails[0]}")
    elif fails:
        print(f"  验证失败 {len(fails)} 项：")
        seen = set()
        for f in fails:
            print(f"    - {f}")
            h = hint_for(f)
            if h not in seen:
                seen.add(h)
                print(f"      → {h}")
    elif mode != "skip":
        cold = f"，浏览器冷启 {boot_s:.1f} s" if boot_s else "，复用已启动浏览器"
        slow = max(timing.values()) if timing else 0
        print(f"  验证通过（{mode}，{len(timing)} 个上下文{cold}，最慢上下文 {slow:.1f} s，拼图 {sheet_s:.1f} s）")
    if vwarns:
        print(f"  布局告警 {len(vwarns)}（不判失败，建议顺手修）：")
        for w in vwarns[:8]:
            print(f"    - {w}")
    if sheet:
        print(f"  截图：{sheet}")
    if ok and mode == "fast":
        print("  提示：这是快速模式，交付前去掉 --fast 跑一次完整模式。")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
