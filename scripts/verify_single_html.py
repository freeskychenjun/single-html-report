# -*- coding: utf-8 -*-
"""单文件 HTML 浏览器自动化验证（playwright 驱动系统 Edge，无需下载浏览器）。

用法：python verify_single_html.py 文件.html [--shots 目录]
退出码：0 通过 / 1 有失败项 / 2 跳过（playwright 或 Edge 不可用）。
上下文：桌面 1280×900、手机 390×844（iOS UA）、安卓微信、安卓 QQ、Q空间、无 JS。
依赖模板钩子：window.__report = { showView(id), drawerOpen(), openStation?(name) }
"""
import argparse, pathlib, sys, time


IOS_UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
WECHAT_UA = ("Mozilla/5.0 (Linux; Android 14; 2304FPN6DC Build/UKQ1.230804.001; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/122.0.6261.119 "
             "Mobile Safari/537.36 XWEB/1220125 MMWEBSDK/20240302 MicroMessenger/8.0.48.2580(0x28003036) WeChat/arm64 Weixin NetType/WIFI Language/zh_CN ABI/arm64")
QQ_UA = ("Mozilla/5.0 (Linux; Android 14; 2304FPN6DC Build/UKQ1.230804.001; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/122.0.6261.119 "
         "Mobile Safari/537.36 XWEB/1220125 MQQBrowser/6.2 TBS/047014 Mobile Safari/537.36 V1_AND_SQ_9.0.0_12345_YYB_D QQ/9.0.0.12345 NetType/WIFI")
QZONE_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_2 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 QQ/9.0.0.12345 "
            "V1_IPH_SQ_9.0.0_12345_YYB_D NetType/WIFI Qzone/8.0.0.iOS")
CONTEXTS = [("desktop", dict(viewport={"width": 1280, "height": 900})),
            ("mobile", dict(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True, user_agent=IOS_UA)),
            ("wechat", dict(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True, user_agent=WECHAT_UA, app="微信")),
            ("qq", dict(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True, user_agent=QQ_UA, app="QQ")),
            ("qzone", dict(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True, user_agent=QZONE_UA, app="QQ 空间")),
            ("dark", dict(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True, user_agent=IOS_UA, color_scheme="dark"))]


def _launch():
    from playwright.sync_api import sync_playwright
    p = sync_playwright().start()
    try:
        browser = p.chromium.launch(channel="msedge")
    except Exception as e:
        p.stop(); raise RuntimeError(f"Edge 不可用: {e}")
    return p, browser


ALLOWED_HOSTS = ("is.autonavi.com",)   # 允许的域名后缀；其余 http(s) 请求一律视为外链


def _host_allowed(url: str) -> bool:
    """按主机名判断，不用子串（否则 https://evil.com/?x=.is.autonavi.com 会被放行）。"""
    from urllib.parse import urlsplit
    host = (urlsplit(url).hostname or "").lower()
    return any(host == h or host.endswith("." + h) for h in ALLOWED_HOSTS)


def _page(browser, url, kwargs, js=True):
    kw = {k: v for k, v in kwargs.items() if k != "app"}
    ctx = browser.new_context(java_script_enabled=js, **kw)
    blocked = []
    def route_handler(route):
        u = route.request.url
        if u.startswith("file:") or u.startswith("data:") or u.startswith("blob:"):
            return route.continue_()
        blocked.append(u)   # 确定性离线：连底图也阻断；外链判定看 blocked 列表
        return route.abort()
    ctx.route("**/*", route_handler)
    pg = ctx.new_page(); errs = []
    pg.on("pageerror", lambda e: errs.append(f"pageerror: {str(e)[:160]}"))
    pg.on("console", lambda m: errs.append(("外链/CSP 违规: " if "Content Security Policy" in m.text else "console.error: ") + m.text[:200]) if m.type == "error" and "Failed to load resource" not in m.text else None)
    pg.goto(url); pg.wait_for_load_state("load")
    if js:
        try:
            pg.wait_for_function("typeof window.__report === 'object'", timeout=5000)
        except Exception:
            pass
        pg.wait_for_timeout(800)
    return ctx, pg, errs, blocked


def verify_no_js(path: pathlib.Path, shots: pathlib.Path, browser=None, written=None):
    """模拟微信文件预览：无 JS 时只应看到 #fallback，外壳全部不可见。"""
    fails = []; own = browser is None
    if own:
        try:
            p, browser = _launch()
        except Exception as e:
            return [f"SKIP: {e}"]
    try:
        ctx, pg, _, _ = _page(browser, path.resolve().as_uri(), dict(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True), js=False)
        shots.mkdir(parents=True, exist_ok=True); f = shots / "nojs.png"; pg.screenshot(path=str(f))
        if written is not None: written.append(f)
        for sel in [".hd", "main", ".ft", ".tabbar", ".drawer"]:
            if pg.locator(sel).count() and pg.locator(sel).first.is_visible():
                fails.append(f"[nojs] {sel} 不应可见")
        if pg.locator("#fallback").count():
            if not pg.locator("#fallback").is_visible():
                fails.append("[nojs] #fallback 应可见")
        else:
            fails.append("[nojs] 缺少 #fallback")
        ctx.close()
    finally:
        if own:
            browser.close(); p.stop()
    return fails


def app_name_in(path: pathlib.Path, ua: str):
    """用给定 UA 打开，读 #wx-name（受限模式名称）；元素不存在返回 ''。"""
    p, browser = _launch()
    try:
        ctx, pg, _, _ = _page(browser, path.resolve().as_uri(), dict(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, user_agent=ua))
        name = pg.locator("#wx-name").inner_text() if pg.locator("#wx-name").count() else ""
        ctx.close(); return name
    finally:
        browser.close(); p.stop()


CHECK_CANVAS = """(id) => { const v = document.getElementById('view-' + id); if (!v) return [];
  return Array.from(v.querySelectorAll('canvas, .leaflet-container, video, img')).filter(e => e.offsetParent !== null && !e.hasAttribute('data-optional'))
    .map(e => [e.tagName.toLowerCase() + (e.className ? '.' + String(e.className).split(' ')[0] : ''), e.clientWidth, e.clientHeight]); }"""


SHEET_ORDER = ["desktop-overview", "desktop-map", "desktop-chart", "desktop-data", "desktop-media", "desktop-calc", "print", "mobile-overview", "mobile-map", "mobile-chart", "mobile-data", "mobile-media", "mobile-calc", "wechat", "qq", "qzone", "dark", "nojs"]
MOBILE_PREFIXES = ("mobile", "wechat", "qq", "qzone", "dark", "nojs")


def make_contact_sheet(shots: pathlib.Path, files=None):
    """把 shots/ 下的截图拼成一张 contact-sheet.jpg（桌面格 3 列、手机格 6 列，带文件名标签），AI 一次看完。
    需要 Pillow；没有或没有截图时返回 None。"""
    if not shots or not shots.is_dir():
        return None
    picked = list(files) if files is not None else list(shots.glob("*.png"))   # 传 files 时只用本次写的截图，不捡旧图
    files = sorted(picked, key=lambda p: (SHEET_ORDER.index(p.stem) if p.stem in SHEET_ORDER else 99, p.stem))
    if not files:
        return None
    try:
        from PIL import Image, ImageDraw, ImageFont
    except Exception:
        return None
    DESK, MOB, PAD, LABEL, COLS_D, COLS_M = (430, 270), (200, 433), 8, 22, 3, 6
    rows, cur, kind = [], [], None
    for f in files:   # 同类截图排同一行
        k = "m" if f.stem.startswith(MOBILE_PREFIXES) else "d"
        if kind != k and cur:
            rows.append((kind, cur)); cur = []
        kind = k; cur.append(f)
    if cur:
        rows.append((kind, cur))
    width = max(COLS_D * (DESK[0] + PAD), COLS_M * (MOB[0] + PAD)) + PAD
    height = sum((DESK[1] if k == "d" else MOB[1]) + LABEL + PAD + PAD for k, _ in rows) + PAD
    sheet = Image.new("RGB", (width, height), (236, 240, 245)); draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("msyh.ttc", 14)
    except Exception:
        font = ImageFont.load_default()
    y = PAD
    for k, fs in rows:
        cw, ch = (DESK if k == "d" else MOB); cols = COLS_D if k == "d" else COLS_M; cell = cw + PAD
        x0 = (width - min(len(fs), cols) * cell) // 2
        for i, f in enumerate(fs):
            if i and i % cols == 0:
                y += ch + LABEL + PAD + PAD; x0 = PAD
            x = x0 + (i % cols) * cell
            draw.rectangle([x, y, x + cw, y + LABEL], fill=(21, 32, 46)); draw.text((x + 6, y + 3), f.stem, fill=(255, 255, 255), font=font)
            try:
                im = Image.open(f).convert("RGB"); im.thumbnail((cw, ch)); sheet.paste(im, (x + (cw - im.width) // 2, y + LABEL + (ch - im.height) // 2))
            except Exception:
                draw.rectangle([x, y + LABEL, x + cw, y + LABEL + ch], outline=(200, 60, 60))
        y += ch + LABEL + PAD + PAD
    out = shots / "contact-sheet.jpg"
    sheet.save(out, "JPEG", quality=80, optimize=True)
    return out


def verify(path: pathlib.Path, shots: pathlib.Path):
    """返回失败项列表；空 = 通过。任一上下文异常都记为失败项并继续跑其余上下文。结束后把截图拼成 shots/contact-sheet.jpg。"""
    fails = []; written = []
    try:
        p, browser = _launch()
    except Exception as e:
        return [f"SKIP: {e}"]
    url = path.resolve().as_uri()
    def _shot(pg, name, **kw):
        shots.mkdir(parents=True, exist_ok=True); f = shots / name; pg.screenshot(path=str(f), **kw); written.append(f)
    try:
        for name, kw in CONTEXTS:
            tag = f"[{name}]"; ctx = None
            try:
                ctx, pg, errs, blocked = _page(browser, url, kw)
                if errs:
                    fails += [f"{tag} {e}" for e in errs]
                ext = [u for u in blocked if not _host_allowed(u)]
                if ext:
                    fails.append(f"{tag} 外部请求 {len(ext)} 个（零外链被破坏）: {ext[0][:80]}")
                if pg.evaluate("document.documentElement.scrollWidth > window.innerWidth"):
                    fails.append(f"{tag} 横向溢出 {pg.evaluate('document.documentElement.scrollWidth')}px")
                has_hook = pg.evaluate("typeof window.__report === 'object' && typeof window.__report.showView === 'function'")
                if not has_hook:
                    fails.append(f"{tag} 缺少 window.__report 钩子（业务脚本未启动？）")
                if pg.locator("#fallback").count() and pg.locator("#fallback").is_visible():
                    fails.append(f"{tag} #fallback 在有 JS 时不应可见")
                for sel in [".hd", "main", ".ft"]:
                    if pg.locator(sel).count() and not pg.locator(sel).first.is_visible():
                        fails.append(f"{tag} {sel} 应可见")
                if "app" in kw and pg.locator("#wx-name").count():
                    got = pg.locator("#wx-name").inner_text()
                    if got != kw["app"]:
                        fails.append(f"{tag} 受限模式名称应为 {kw['app']}，实得 {got!r}")
                    if not pg.locator("#wx-banner").is_visible():
                        fails.append(f"{tag} 受限模式下 #wx-banner 应可见")
                elif "app" not in kw and pg.locator("#wx-banner").count() and pg.locator("#wx-banner").is_visible():
                    fails.append(f"{tag} 非受限模式下 #wx-banner 不应可见")
                per_view_shots = name in ("desktop", "mobile")
                initial = pg.evaluate("(location.hash || '#overview').slice(1)")
                if has_hook:
                    views = pg.evaluate("Array.from(document.querySelectorAll('.view')).map(v => v.id.replace('view-',''))")
                    if name not in ("desktop", "mobile"):
                        views = []   # 其余上下文只查首屏、钩子、横幅、触控、真实点击，控制耗时
                    for vid in views:
                        pg.evaluate(f"__report.showView('{vid}')")
                        try:
                            pg.wait_for_function(f"document.querySelector('.view.on') && document.querySelector('.view.on').id === 'view-{vid}'", timeout=3000)
                        except Exception:
                            pass
                        pg.wait_for_timeout(200); pg.evaluate("window.scrollTo(0,0)")
                        if pg.locator(f"#view-{vid}").count() and not pg.locator(f"#view-{vid}").is_visible():
                            fails.append(f"{tag} 视图 {vid} 未显示")
                        if pg.evaluate("document.documentElement.scrollWidth > window.innerWidth"):
                            fails.append(f"{tag} 视图 {vid} 横向溢出")
                        lacks = pg.evaluate("""(vid) => { const v = document.getElementById('view-' + vid); if (!v) return [];
                          const out = [];
                          if (v.querySelector('#map') && !v.querySelector('.leaflet-container')) out.push('地图容器 #map 里没有 leaflet（HOOKS 静默失败？）');
                          if (v.querySelector('.c') && !v.querySelector('.c canvas')) out.push('图表容器 .c 里没有 canvas（HOOKS 静默失败？）');
                          return out; }""", vid)
                        for msg in lacks:
                            fails.append(f"{tag} 视图 {vid}: {msg}")
                        for what, w, h in pg.evaluate(CHECK_CANVAS, vid):
                            if w <= 0 or h <= 0:
                                fails.append(f"{tag} 视图 {vid} 画布/媒体 {what} 尺寸为 {w}×{h}")
                        rows = pg.evaluate(f"(() => {{ const v = document.getElementById('view-{vid}'); if (!v) return [0,0]; return [Array.from(v.querySelectorAll('table')).map(t => t.querySelectorAll('tbody tr').length), v.querySelectorAll('.kpi').length]; }})()")
                        tables, kpis = rows
                        if tables and min(tables) == 0:
                            fails.append(f"{tag} 视图 {vid} 表格为空（tbody 0 行）")
                        if pg.evaluate(f"!!document.querySelector('#view-{vid} #kpis')") and kpis == 0:
                            fails.append(f"{tag} 视图 {vid} KPI 区为空")
                        if pg.locator("#view-" + vid + " video").count():
                            pg.wait_for_timeout(600)
                            err = pg.evaluate("document.querySelector('#view-" + vid + " video').error")
                            if err:
                                fails.append(f"{tag} 视图 {vid} 视频 error code={err.get('code')}")
                        if pg.locator("#view-" + vid + " .leaflet-container").count() and pg.locator("#offline").count():
                            pg.wait_for_timeout(400)
                            if not pg.locator("#offline").is_visible():
                                fails.append(f"{tag} 视图 {vid} 离线时应显示 #offline 横幅")
                        if per_view_shots:
                            _shot(pg, f"{name}-{vid}.png")
                    hook_errors = pg.evaluate("Array.from(document.querySelectorAll('[data-hook-error]')).map(function (e) { return e.getAttribute('data-hook-error'); })")
                    if hook_errors:
                        fails.append(f"{tag} 视图初始化失败（红卡）: {hook_errors} —— 拼图里能看到，属阻断性问题")
                    # 手机类上下文：真实点击一次底部 tab，并检查触控目标 ≥ 44×44
                    if kw.get("viewport", {}).get("width", 9999) <= 768 and pg.locator(".tabbar .tab").count() >= 2:
                        target = pg.locator(".tabbar .tab").nth(1).get_attribute("data-view")
                        pg.locator(".tabbar .tab").nth(1).click(); pg.wait_for_timeout(300)
                        now = pg.evaluate("(document.querySelector('.view.on') || {id: ''}).id.replace('view-','')")
                        if now != target:
                            fails.append(f"{tag} 真实点击底部 tab 未切换视图（期望 {target}，实得 {now!r}）")
                    if kw.get("viewport", {}).get("width", 9999) <= 768:
                        small = pg.evaluate("""() => Array.from(document.querySelectorAll('button, .tab, input, .leaflet-bar a')).filter(e => e.offsetParent !== null)
                          .map(e => { const r = e.getBoundingClientRect(); return [(e.id || e.className || e.tagName).toString().slice(0, 30), Math.round(r.width), Math.round(r.height)]; }).filter(x => x[1] < 44 || x[2] < 44)""")
                        if small:
                            fails.append(f"{tag} 触控目标小于 44×44: {small[:3]}")
                    if pg.evaluate("typeof __report.openStation === 'function'") and views:
                        pg.evaluate("__report.showView('map')"); pg.wait_for_timeout(400)
                        pg.evaluate("__report.openStation()"); pg.wait_for_timeout(400)
                        if pg.evaluate("typeof __report.drawerOpen === 'function'") and not pg.evaluate("__report.drawerOpen()"):
                            fails.append(f"{tag} 抽屉未打开")
                        pg.go_back(); pg.wait_for_timeout(400)
                        if pg.evaluate("typeof __report.drawerOpen === 'function'") and pg.evaluate("__report.drawerOpen()"):
                            fails.append(f"{tag} 返回键未关闭抽屉")
                    # 打印：所有视图应可见且画布有尺寸（桌面上下文做一次）
                    if name == "desktop":
                        pg.emulate_media(media="print"); pg.evaluate("window.dispatchEvent(new Event('beforeprint'))"); pg.wait_for_timeout(400)
                        hidden_views = pg.evaluate("Array.from(document.querySelectorAll('.view')).filter(v => getComputedStyle(v).display === 'none').map(v => v.id)")
                        if hidden_views:
                            fails.append(f"{tag} 打印时视图不可见: {hidden_views[:3]}")
                        for vid in views:
                            lacks = pg.evaluate("""(vid) => { const v = document.getElementById('view-' + vid); if (!v) return [];
                          const out = [];
                          if (v.querySelector('#map') && !v.querySelector('.leaflet-container')) out.push('地图容器 #map 里没有 leaflet（HOOKS 静默失败？）');
                          if (v.querySelector('.c') && !v.querySelector('.c canvas')) out.push('图表容器 .c 里没有 canvas（HOOKS 静默失败？）');
                          return out; }""", vid)
                        for msg in lacks:
                            fails.append(f"{tag} 视图 {vid}: {msg}")
                        for what, w, h in pg.evaluate(CHECK_CANVAS, vid):
                                if w <= 0 or h <= 0:
                                    fails.append(f"{tag} 打印时视图 {vid} 画布/媒体 {what} 尺寸为 {w}×{h}")
                        _shot(pg, "print.png")   # 首屏即可；视图可见性与画布尺寸已在上面断言
                        pg.evaluate("window.dispatchEvent(new Event('afterprint'))"); pg.emulate_media(media="screen")
                    pg.evaluate(f"__report.showView('{initial}')"); pg.wait_for_timeout(200)
                pg.evaluate("window.scrollTo(0,0)"); _shot(pg, f"{name}.png")
            except Exception as e:
                fails.append(f"{tag} 异常: {str(e)[:200]}")
            finally:
                if ctx is not None:
                    ctx.close()
        fails += verify_no_js(path, shots, browser, written)
    finally:
        browser.close(); p.stop()
    make_contact_sheet(shots, files=written)
    return fails


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="单文件 HTML 浏览器自动化验证")
    ap.add_argument("file"); ap.add_argument("--shots", default="shots")
    a = ap.parse_args(argv)
    t0 = time.time(); fails = verify(pathlib.Path(a.file), pathlib.Path(a.shots))
    if len(fails) == 1 and fails[0].startswith("SKIP"):
        print(fails[0]); return 2
    for f in fails:
        print("  FAIL", f)
    sheet = pathlib.Path(a.shots) / "contact-sheet.jpg"
    print(f"验证 {pathlib.Path(a.file).name}: {'通过' if not fails else f'{len(fails)} 项失败'}（{time.time()-t0:.0f}s，截图 {a.shots}）")
    if sheet.exists():
        print(f"拼图: {sheet}  ← 看这一张即可，需要细节再读单张")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
