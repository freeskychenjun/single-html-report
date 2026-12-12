# -*- coding: utf-8 -*-
"""单文件 HTML 浏览器自动化验证（playwright 驱动系统 Edge，无需下载浏览器）。

用法：
  python verify_single_html.py 文件.html [--shots 目录] [--fast] [--jobs N] [--json]

退出码：0 通过 / 1 有失败项 / 2 跳过（playwright 或 Edge 不可用）。
上下文：桌面 1280×900、手机 390×844（iOS UA）、安卓微信、安卓 QQ、Q空间、深色、无 JS。

性能设计（2026-12 提速改造，7 上下文并发）：
  * 单个 Edge 实例内 7 个 BrowserContext 并发跑（asyncio.gather），墙钟 ≈ 最慢分支；
  * 固定 sleep 全部换成事件驱动等待（load / __report / 双 rAF / 轮询到条件成立上限超时）；
  * 每个视图的全部 DOM 断言合并成一次 evaluate 探针，避免逐条 IPC 往返；
  * 截图走 CDP Page.captureScreenshot，跳过 Playwright 的稳定性等待与 PNG 二次编码；
  * `--fast` 只跑桌面 + 手机（迭代用），默认 full 跑满 7 个上下文（交付用）；
  * 同一进程内多次调用复用同一个 Edge（BrowserSession），回归测试与批量验证零冷启。
  实测：冷启 full ≈ 5.3 s，复用 full ≈ 2.7 s，复用 fast ≈ 1.4 s（原 28–32 s）。

依赖模板钩子：window.__report = { showView(id), drawerOpen(), openStation?(name) }
"""
import argparse, asyncio, base64, json, pathlib, sys, threading, time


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

ALLOWED_HOSTS = ("is.autonavi.com",)   # 允许的域名后缀；其余 http(s) 请求一律视为外链

# 双 rAF 后的一次有界 settle：兜住"首帧之后才发生的 DOM 变更"（旧版每视图固定等 200 ms 的等价物）。
# 上下文并发执行，所以它只付一次 0.2 s；设 0 可关掉。
SETTLE_MS = 200


def _host_allowed(url: str) -> bool:
    """按主机名判断，不用子串（否则 https://evil.com/?x=.is.autonavi.com 会被放行）。"""
    from urllib.parse import urlsplit
    host = (urlsplit(url).hostname or "").lower()
    return any(host == h or host.endswith("." + h) for h in ALLOWED_HOSTS)


# --------------------------------------------------------------------------- 浏览器会话
def _edge_pids():
    """当前所有 Edge/Chromium 进程 pid 集合（用于识别本次 launch 拉起了哪些进程）。"""
    try:
        import psutil
    except Exception:
        return set()
    out = set()
    for p in psutil.process_iter(["pid", "name"]):
        try:
            n = (p.info.get("name") or "").lower()
            if n in ("msedge.exe", "chrome.exe", "msedgewebview2.exe"):
                out.add(p.info["pid"])
        except Exception:
            pass
    return out


class BrowserSession:
    """一个常驻的 async playwright + Edge，在独立线程的事件循环里跑。

    为什么不用 `asyncio.run` 每次起停：Edge 冷启 ~1.5 s、优雅关闭 ~1–7 s；回归测试要跑十几次
    verify，这部分开销比验证本身还大。会话把二者都摊薄到一次。
    """

    def __init__(self, channel: str = "msedge", timeout: float = 90.0):
        self._channel = channel
        self._loop = None
        self._thread = threading.Thread(target=self._run, name="sht-browser", daemon=True)
        self._ready = threading.Event()
        self._error = None
        self._pwcm = None
        self._pw = None
        self._browser = None
        self._owned_pids = []
        self.boot_s = 0.0
        self._thread.start()
        if not self._ready.wait(timeout):
            raise RuntimeError("Edge 启动超时（90 s）")
        if self._error is not None:
            raise RuntimeError(f"Edge 不可用: {self._error}")

    # 并发多上下文时，非前置页面会被 Chrome 判定为 backgrounded：rAF 被节流到 1 Hz 甚至暂停，
    # evaluate 里的 rAF Promise 会一直不 resolve（旧实现的“卡住 3 分钟”就是这么来的）。
    # 这几个开关关掉后台节流，是并发验证能稳定跑的前提。
    LAUNCH_ARGS = ["--disable-background-timer-throttling", "--disable-backgrounding-occluded-windows",
                   "--disable-renderer-backgrounding", "--disable-features=CalculateNativeWinOcclusion"]

    def _run(self):
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop

        async def boot():
            from playwright.async_api import async_playwright
            t_boot = time.perf_counter()
            before = _edge_pids()
            self._pwcm = async_playwright()
            self._pw = await self._pwcm.__aenter__()
            self._browser = await self._pw.chromium.launch(channel=self._channel, args=list(self.LAUNCH_ARGS))
            after = _edge_pids()
            self._owned_pids = sorted(after - before, reverse=True)
            self.boot_s = round(time.perf_counter() - t_boot, 2)

        try:
            loop.run_until_complete(boot())
        except BaseException as e:      # noqa: BLE001 - 原样转给主线程
            self._error = e
        self._ready.set()
        if self._error is not None:
            try:
                loop.run_until_complete(self._shutdown())
            finally:
                loop.close()
            return
        loop.run_forever()
        try:
            loop.run_until_complete(self._shutdown())
        finally:
            loop.close()

    async def _shutdown(self):
        """优雅关闭 + 快速兜底。

        Edge 的 graceful close 实测 8–20 s（本机 Windows 10 + 已装 Edge），而进程一旦被 kill，
        close() 立刻返回。所以先 kill 自己拉起来的浏览器进程，再 close，整体 < 1 s。
        """
        if self._browser is not None:
            self._kill_owned()
            try:
                await asyncio.wait_for(self._browser.close(), timeout=3.0)
            except Exception:
                pass
        if self._pwcm is not None:
            try:
                await self._pwcm.__aexit__(None, None, None)
            except Exception:
                pass

    def _kill_owned(self):
        for pid in getattr(self, "_owned_pids", ()):  # 先杀渲染进程再杀主进程，避免它重建子进程
            try:
                import psutil
                p = psutil.Process(pid)
                p.kill()
            except Exception:
                pass

    @property
    def browser(self):
        return self._browser

    def run(self, coro):
        """把协程提交到会话线程的事件循环，阻塞取结果。"""
        if self._loop is None or not self._loop.is_running():
            raise RuntimeError("浏览器会话未运行")
        fut = asyncio.run_coroutine_threadsafe(coro, self._loop)
        return fut.result()

    def close(self):
        if self._loop is not None and self._loop.is_running():
            self._loop.call_soon_threadsafe(self._loop.stop)
        if self._thread.is_alive():
            self._thread.join(timeout=30)


_DEFAULT_SESSION = None
_DEFAULT_LOCK = threading.Lock()
_ATEXIT_DONE = False


def get_session() -> BrowserSession:
    """进程级共享会话（回归测试、连续 verify 复用同一个 Edge）。"""
    global _DEFAULT_SESSION, _ATEXIT_DONE
    with _DEFAULT_LOCK:
        if _DEFAULT_SESSION is None:
            _DEFAULT_SESSION = BrowserSession()
            if not _ATEXIT_DONE:      # 进程退出时收掉 Edge，避免留下孤儿进程
                import atexit
                atexit.register(close_session)
                _ATEXIT_DONE = True
        return _DEFAULT_SESSION


def close_session():
    global _DEFAULT_SESSION
    with _DEFAULT_LOCK:
        s, _DEFAULT_SESSION = _DEFAULT_SESSION, None
    if s is not None:
        s.close()


def _launch():
    """兼容旧调用：返回 (playwright 启动器, browser)。仅在没有会话可用时使用。"""
    from playwright.sync_api import sync_playwright
    p = sync_playwright().start()
    try:
        browser = p.chromium.launch(channel="msedge")
    except Exception as e:
        p.stop()
        raise RuntimeError(f"Edge 不可用: {e}")
    return p, browser


# --------------------------------------------------------------------------- 页面就绪 / 探针
async def _limited(coro, timeout: float):
    """限时等待一个协程；超时后放弃并读掉底层 future 的结局（避免 asyncio 报 future exception 噪音）。"""
    t = asyncio.ensure_future(coro)
    done, _ = await asyncio.wait({t}, timeout=timeout)
    if t in done:
        return t.result()          # 异常原样抛出
    def _swallow(f):
        if not f.cancelled():
            f.exception()
    t.add_done_callback(_swallow)
    raise asyncio.TimeoutError


async def _raf(pg, n: int = 1):
    """等 n 帧（替代固定 sleep：布局与首帧绘制都已经发生）。

    双保险：rAF 与 setTimeout 竞速，并且整次 evaluate 有硬超时——后台页面节流时 rAF 可能永不触发，
    没有这两层就会出现“验证卡死几分钟”的假死。"""
    js = """(n) => new Promise(r => {
      let done = false, i = 0;
      const fin = () => { if (!done) { done = true; r(); } };
      const tick = () => { if (++i >= n) return fin(); requestAnimationFrame(tick); };
      requestAnimationFrame(tick);
      setTimeout(fin, 200);
    })"""
    try:
        await _limited(pg.evaluate(js, n), 2.0)
    except Exception:
        pass


async def _ev(pg, expr, arg=None, timeout: float = 15.0):
    """evaluate 的硬超时包装：任何探针都不允许无限等待（Playwright 的 evaluate 默认无超时）。"""
    try:
        if arg is None:
            return await _limited(pg.evaluate(expr), timeout)
        return await _limited(pg.evaluate(expr, arg), timeout)
    except asyncio.TimeoutError:
        raise RuntimeError(f"页面探针超时（{timeout:.0f}s）：页面可能被后台节流或主线程卡死")


async def _wait_ready(pg):
    try:
        await pg.wait_for_function("typeof window.__report === 'object'", timeout=5000)
    except Exception:
        pass
    try:
        await pg.wait_for_function("document.fonts ? document.fonts.status === 'loaded' : true", timeout=1500)
    except Exception:
        pass
    await _raf(pg, 2)
    # 双 rAF 之后仍可能有一次"数据后到"的 DOM 变更（定时器/动画在首帧后清空表格之类）。
    # 旧版每个视图固定等 200 ms 就是为了兜住它；这里只等一次（7 个上下文并发，墙钟 +0.2 s）。
    if SETTLE_MS:
        await pg.wait_for_timeout(SETTLE_MS)


SHELL_PROBE = """() => {
  const vis = (sel) => { const e = document.querySelector(sel); if (!e) return null;
    const s = getComputedStyle(e); const r = e.getBoundingClientRect();
    return !(e.hidden || s.display === 'none' || s.visibility === 'hidden') && (r.width > 0 || r.height > 0); };
  return {
    overflow: document.documentElement.scrollWidth - window.innerWidth,
    hasHook: typeof window.__report === 'object' && typeof window.__report.showView === 'function',
    hasOpenStation: !!(window.__report && typeof window.__report.openStation === 'function'),
    fallback: vis('#fallback'), hd: vis('.hd'), main: vis('main'), ft: vis('.ft'),
    hasWxName: !!document.querySelector('#wx-name'),
    wxName: (document.querySelector('#wx-name') || {textContent: ''}).textContent.trim(),
    hasWxBanner: !!document.querySelector('#wx-banner'), wxBanner: vis('#wx-banner'),
    views: Array.from(document.querySelectorAll('.view')).map(v => v.id.replace('view-', '')),
    initial: (location.hash || '#overview').slice(1),
    touchSmall: window.innerWidth <= 768 ? Array.from(document.querySelectorAll('button, .tab, input, .leaflet-bar a')).filter(e => e.offsetParent !== null)
      .map(e => { const r = e.getBoundingClientRect(); return [(e.id || e.className || e.tagName).toString().slice(0, 30), Math.round(r.width), Math.round(r.height)]; })
      .filter(x => x[1] < 44 || x[2] < 44) : []
  };
}"""

VIEW_PROBE = """async (vid) => {
  const out = {visible: false, overflow: 0, lacks: [], media: [], tables: [], kpis: 0, hasKpis: false,
               video: false, videoError: 0, leaflet: false, offline: null, warns: []};
  const el = document.getElementById('view-' + vid);
  if (!el) return out;
  const s = getComputedStyle(el), r = el.getBoundingClientRect();
  out.visible = !(el.hidden || s.display === 'none' || s.visibility === 'hidden') && (r.width > 0 || r.height > 0);
  out.overflow = document.documentElement.scrollWidth - window.innerWidth;
  if (el.querySelector('#map') && !el.querySelector('.leaflet-container')) out.lacks.push('地图容器 #map 里没有 leaflet（HOOKS 静默失败？）');
  if (el.querySelector('.c') && !el.querySelector('.c canvas')) out.lacks.push('图表容器 .c 里没有 canvas（HOOKS 静默失败？）');
  Array.from(el.querySelectorAll('canvas, .leaflet-container, video, img')).filter(e => e.offsetParent !== null && !e.hasAttribute('data-optional'))
    .forEach(e => out.media.push([e.tagName.toLowerCase() + (e.className ? '.' + String(e.className).split(' ')[0] : ''), e.clientWidth, e.clientHeight]));
  out.tables = Array.from(el.querySelectorAll('table')).map(t => t.querySelectorAll('tbody tr').length);
  out.kpis = el.querySelectorAll('.kpi').length;
  out.hasKpis = !!el.querySelector('#kpis');
  const v = el.querySelector('video');
  out.video = !!v;
  if (v) {
    if (v.readyState < 1 && !v.error) {
      await new Promise(res => { const done = () => res();
        v.addEventListener('loadedmetadata', done, {once: true});
        v.addEventListener('error', done, {once: true});
        setTimeout(done, 800); });
    }
    out.videoError = v.error ? v.error.code : 0;
  }
  out.leaflet = !!el.querySelector('.leaflet-container');
  const off = document.getElementById('offline');
  if (out.leaflet && off) {
    if (off.hidden) {
      await new Promise(res => {
        const t0 = performance.now();
        const poll = () => { if (!off.hidden || performance.now() - t0 > 900) res(); else setTimeout(poll, 25); };
        poll();
      });
    }
    out.offline = !off.hidden;
  }
  /* ---- 下面只产生 WARN：布局/内容质量的确定性体检，替代“靠人眼看截图才发现” ---- */
  try {
    el.querySelectorAll('.kpi').forEach(k => {
      if (k.scrollWidth > k.clientWidth + 2) {
        const lab = k.querySelector('.l'); out.warns.push('KPI 卡片内容溢出：' + (lab ? lab.textContent.trim().slice(0, 20) : ''));
      }
    });
    el.querySelectorAll('.c canvas').forEach(c => {
      try {
        if (!c.width || !c.height) return;
        const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
        let nz = 0;
        for (let i = 3; i < d.length; i += 4 * 97) { if (d[i]) { nz++; if (nz > 2) break; } }
        if (!nz) out.warns.push('图表画布全透明（疑似空图）');
      } catch (e) { /* getImageData 失败不算问题 */ }
    });
    const hd = document.querySelector('.hd'), lg = el.querySelector('.legend');
    if (hd && lg) {
      const a = hd.getBoundingClientRect(), b = lg.getBoundingClientRect();
      if (b.top < a.bottom - 2 && b.bottom > a.top + 2) out.warns.push('图例与页头重叠');
    }
    el.querySelectorAll('td, .kpi .v, h2.h2').forEach(e => {
      const cs = getComputedStyle(e);
      if (cs.overflow !== 'visible' && e.scrollHeight > e.clientHeight + 6) {
        out.warns.push('内容被裁切：' + (e.textContent || '').trim().slice(0, 16));
      }
    });
  } catch (e) { /* 体检失败不影响判定 */ }
  return out;
}"""

DRAWER_PROBE = """() => ({open: (window.__report && typeof __report.drawerOpen === 'function') ? !!__report.drawerOpen() : null,
                         has: !!(window.__report && typeof __report.drawerOpen === 'function')})"""

HIDDEN_VIEWS_PROBE = """() => Array.from(document.querySelectorAll('.view')).filter(v => getComputedStyle(v).display === 'none').map(v => v.id)"""


async def _new_page(browser, url, kwargs, js=True):
    """建上下文 + 路由（确定性离线）+ 事件收集，返回 (ctx, pg, errs, blocked)。"""
    kw = {k: v for k, v in kwargs.items() if k != "app"}
    ctx = await browser.new_context(java_script_enabled=js, **kw)
    blocked = []

    async def route_handler(route):
        u = route.request.url
        if u.startswith("file:") or u.startswith("data:") or u.startswith("blob:"):
            await route.continue_()
            return
        blocked.append(u)   # 确定性离线：连底图也阻断；外链判定看 blocked 列表
        await route.abort()

    await ctx.route("**/*", route_handler)
    pg = await ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(f"pageerror: {str(e)[:160]}"))
    pg.on("console", lambda m: errs.append(("外链/CSP 违规: " if "Content Security Policy" in m.text else "console.error: ") + m.text[:200])
          if m.type == "error" and "Failed to load resource" not in m.text else None)
    await pg.goto(url)
    await pg.wait_for_load_state("load")
    if js:
        await _wait_ready(pg)
    return ctx, pg, errs, blocked


async def _shot(pg, shots: pathlib.Path, name: str, written: list, cdp=None):
    """CDP 截图为 PNG（与旧版文件名/格式一致），CDP 不可用时退回 Playwright。"""
    shots.mkdir(parents=True, exist_ok=True)
    f = shots / name
    if cdp is not None:
        try:
            res = await cdp.send("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": False})
            f.write_bytes(base64.b64decode(res["data"]))
            written.append(f)
            return
        except Exception:
            pass
    try:
        await pg.screenshot(path=str(f))
        written.append(f)
    except Exception:
        pass


async def _run_context(browser, name, kwargs, url, shots, written, fails, warns, timings):
    tag = f"[{name}]"
    t_ctx = time.perf_counter()
    ctx = None
    try:
        ctx, pg, errs, blocked = await _new_page(browser, url, kwargs)
        cdp = None
        try:
            cdp = await ctx.new_cdp_session(pg)
        except Exception:
            cdp = None
        if errs:
            fails += [f"{tag} {e}" for e in errs]
        ext = [u for u in blocked if not _host_allowed(u)]
        if ext:
            fails.append(f"{tag} 外部请求 {len(ext)} 个（零外链被破坏）: {ext[0][:80]}")
        shell = await _ev(pg, SHELL_PROBE)
        if shell["overflow"] > 0:
            fails.append(f"{tag} 横向溢出 {shell['overflow']}px")
        if not shell["hasHook"]:
            fails.append(f"{tag} 缺少 window.__report 钩子（业务脚本未启动？）")
        if shell["fallback"]:
            fails.append(f"{tag} #fallback 在有 JS 时不应可见")
        for sel, key in ((".hd", "hd"), ("main", "main"), (".ft", "ft")):
            if shell[key] is False:
                fails.append(f"{tag} {sel} 应可见")
        app = kwargs.get("app")
        if app is not None:
            if shell["hasWxName"]:
                if shell["wxName"] != app:
                    fails.append(f"{tag} 受限模式名称应为 {app}，实得 {shell['wxName']!r}")
                if not shell["wxBanner"]:
                    fails.append(f"{tag} 受限模式下 #wx-banner 应可见")
        elif shell["hasWxBanner"] and shell["wxBanner"]:
            fails.append(f"{tag} 非受限模式下 #wx-banner 不应可见")

        per_view_shots = name in ("desktop", "mobile")
        views = shell["views"] if shell["hasHook"] else []
        if name not in ("desktop", "mobile"):
            views = []   # 其余上下文只查首屏、钩子、横幅、触控、真实点击，控制耗时

        for vid in views:
            await _ev(pg, f"__report.showView('{vid}')")
            try:
                await pg.wait_for_function(
                    f"document.querySelector('.view.on') && document.querySelector('.view.on').id === 'view-{vid}'", timeout=3000)
            except Exception:
                pass
            await _raf(pg, 2)
            await _ev(pg, "window.scrollTo(0, 0)")
            info = await _ev(pg, VIEW_PROBE, vid, timeout=20)
            if not info["visible"]:
                fails.append(f"{tag} 视图 {vid} 未显示")
            if info["overflow"] > 0:
                fails.append(f"{tag} 视图 {vid} 横向溢出")
            for msg in info["lacks"]:
                fails.append(f"{tag} 视图 {vid}: {msg}")
            for what, w, h in info["media"]:
                if w <= 0 or h <= 0:
                    fails.append(f"{tag} 视图 {vid} 画布/媒体 {what} 尺寸为 {w}×{h}")
            tables = info["tables"]
            if tables and min(tables) == 0:
                fails.append(f"{tag} 视图 {vid} 表格为空（tbody 0 行）")
            if info["hasKpis"] and info["kpis"] == 0:
                fails.append(f"{tag} 视图 {vid} KPI 区为空")
            if info["video"] and info["videoError"]:
                fails.append(f"{tag} 视图 {vid} 视频 error code={info['videoError']}")
            if info["leaflet"] and info["offline"] is not None and not info["offline"]:
                fails.append(f"{tag} 视图 {vid} 离线时应显示 #offline 横幅")
            for wmsg in info["warns"]:
                warns.append(f"{tag} 视图 {vid} {wmsg}")
            if per_view_shots:
                await _shot(pg, shots, f"{name}-{vid}.png", written, cdp)

        if shell["hasHook"]:
            hook_errors = await _ev(pg, "Array.from(document.querySelectorAll('[data-hook-error]')).map(function (e) { return e.getAttribute('data-hook-error'); })")
            if hook_errors:
                fails.append(f"{tag} 视图初始化失败（红卡）: {hook_errors} —— 拼图里能看到，属阻断性问题")
            # 手机类上下文：真实点击一次底部 tab
            if kwargs.get("viewport", {}).get("width", 9999) <= 768 and await pg.locator(".tabbar .tab").count() >= 2:
                tab = pg.locator(".tabbar .tab").nth(1)
                target = await tab.get_attribute("data-view")
                await tab.click()
                try:
                    await pg.wait_for_function(f"(document.querySelector('.view.on') || {{id: ''}}).id === 'view-{target}'", timeout=1500)
                except Exception:
                    pass
                now = await _ev(pg, "(document.querySelector('.view.on') || {id: ''}).id.replace('view-', '')")
                if now != target:
                    fails.append(f"{tag} 真实点击底部 tab 未切换视图（期望 {target}，实得 {now!r}）")
            if kwargs.get("viewport", {}).get("width", 9999) <= 768 and shell["touchSmall"]:
                fails.append(f"{tag} 触控目标小于 44×44: {shell['touchSmall'][:3]}")
            if shell["hasOpenStation"] and views:
                await _ev(pg, "__report.showView('map')")
                await _raf(pg, 1)
                await _ev(pg, "__report.openStation()")
                try:
                    await pg.wait_for_function("__report.drawerOpen && __report.drawerOpen()", timeout=1500)
                except Exception:
                    pass
                drawer = await _ev(pg, DRAWER_PROBE)
                if drawer["has"] and not drawer["open"]:
                    fails.append(f"{tag} 抽屉未打开")
                await pg.go_back()
                try:
                    await pg.wait_for_function("!__report.drawerOpen()", timeout=1500)
                except Exception:
                    pass
                drawer = await _ev(pg, DRAWER_PROBE)
                if drawer["has"] and drawer["open"]:
                    fails.append(f"{tag} 返回键未关闭抽屉")
            # 打印：所有视图应可见且画布有尺寸（桌面上下文做一次）
            if name == "desktop":
                await pg.emulate_media(media="print")
                await _ev(pg, "window.dispatchEvent(new Event('beforeprint'))")
                try:
                    await pg.wait_for_function("document.body.classList.contains('printing')", timeout=1000)
                except Exception:
                    pass
                await _raf(pg, 2)
                hidden_views = await _ev(pg, HIDDEN_VIEWS_PROBE)
                if hidden_views:
                    fails.append(f"{tag} 打印时视图不可见: {hidden_views[:3]}")
                for vid in views:
                    info = await _ev(pg, VIEW_PROBE, vid, timeout=20)
                    for msg in info["lacks"]:
                        fails.append(f"{tag} 视图 {vid}: {msg}")
                    for what, w, h in info["media"]:
                        if w <= 0 or h <= 0:
                            fails.append(f"{tag} 打印时视图 {vid} 画布/媒体 {what} 尺寸为 {w}×{h}")
                await _shot(pg, shots, "print.png", written, cdp)   # 首屏即可；可见性与画布尺寸已断言
                await _ev(pg, "window.dispatchEvent(new Event('afterprint'))")
                await pg.emulate_media(media="screen")
            await _ev(pg, f"__report.showView('{shell['initial']}')")
            await _raf(pg, 1)
        await _ev(pg, "window.scrollTo(0, 0)")
        await _shot(pg, shots, f"{name}.png", written, cdp)
    except Exception as e:      # noqa: BLE001 - 单个上下文失败不影响其余
        fails.append(f"{tag} 异常: {str(e)[:200]}")
    finally:
        if ctx is not None:
            try:
                await ctx.close()
            except Exception:
                pass
        timings[name] = round(time.perf_counter() - t_ctx, 2)


async def _run_nojs(browser, url, shots, written, fails, timings):
    """模拟微信文件预览：无 JS 时只应看到 #fallback，外壳全部不可见。"""
    tag = "[nojs]"
    t_ctx = time.perf_counter()
    ctx = None
    try:
        ctx, pg, _, _ = await _new_page(browser, url, dict(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True), js=False)
        cdp = None
        try:
            cdp = await ctx.new_cdp_session(pg)
        except Exception:
            cdp = None
        await _raf(pg, 1)
        await _shot(pg, shots, "nojs.png", written, cdp)
        shell = await _ev(pg, """() => { const vis = (sel) => { const e = document.querySelector(sel); if (!e) return null;
          const s = getComputedStyle(e); const r = e.getBoundingClientRect();
          return !(e.hidden || s.display === 'none' || s.visibility === 'hidden') && (r.width > 0 || r.height > 0); };
          return {hd: vis('.hd'), main: vis('main'), ft: vis('.ft'), tabbar: vis('.tabbar'), drawer: vis('.drawer'), fallback: vis('#fallback'), hasFallback: !!document.querySelector('#fallback')}; }""")
        for sel, key in ((".hd", "hd"), ("main", "main"), (".ft", "ft"), (".tabbar", "tabbar"), (".drawer", "drawer")):
            if shell[key]:
                fails.append(f"{tag} {sel} 不应可见")
        if not shell["hasFallback"]:
            fails.append(f"{tag} 缺少 #fallback")
        elif not shell["fallback"]:
            fails.append(f"{tag} #fallback 应可见")
    except Exception as e:      # noqa: BLE001
        fails.append(f"{tag} 异常: {str(e)[:200]}")
    finally:
        if ctx is not None:
            try:
                await ctx.close()
            except Exception:
                pass
        timings["nojs"] = round(time.perf_counter() - t_ctx, 2)
    return fails


async def _verify(path, shots, mode, browser, jobs, state):
    url = path.resolve().as_uri()
    fails, warns, written, timings = [], [], [], {}
    names = [n for n, _ in CONTEXTS] if mode == "full" else ["desktop", "mobile"]
    limit = jobs or (len(names) + 1 if mode == "full" else len(names))
    sem = asyncio.Semaphore(max(1, limit))

    async def one(name, kwargs):
        async with sem:
            await _run_context(browser, name, kwargs, url, shots, written, fails, warns, timings)

    tasks = [one(n, kw) for n, kw in CONTEXTS if n in names]
    # 无脚本预览在两种模式下都与其它上下文并发跑：串行跑会白等 ~2 s（曾经的坑）
    tasks.append(_run_nojs(browser, url, shots, written, fails, timings))
    await asyncio.gather(*tasks)
    state.update(fails=fails, warnings=warns, written=written, timings=timings, mode=mode)
    return fails


# --------------------------------------------------------------------------- 公开 API
def verify(path: pathlib.Path, shots: pathlib.Path, mode: str = "full", session=None, jobs=None):
    """返回失败项列表；空 = 通过。任一上下文异常都记为失败项并继续跑其余上下文。

    mode="full"（默认）跑 7 个上下文 + 无脚本；mode="fast" 只跑桌面 + 手机（迭代微调用）。
    session：BrowserSession；省略时复用进程级共享会话（回归测试因此零冷启）。
    """
    path, shots = pathlib.Path(path), pathlib.Path(shots)
    sess = session or get_session()
    state = {}
    try:
        fails = sess.run(_verify(path, shots, mode, sess.browser, jobs, state))
    except Exception as e:      # noqa: BLE001 - 共享会话坏了就重建一次（自带会话则原样抛）
        if session is not None:
            raise
        close_session()
        sess = get_session()
        state = {}
        fails = sess.run(_verify(path, shots, mode, sess.browser, jobs, state))
    global LAST_REPORT
    t_sheet = time.perf_counter()
    make_contact_sheet(shots, files=state.get("written"))
    state["boot_s"] = getattr(sess, "boot_s", 0.0)
    state["sheet_s"] = round(time.perf_counter() - t_sheet, 2)
    LAST_REPORT = dict(state, path=str(path), shots=str(shots))
    return fails


LAST_REPORT = {}


def verify_no_js(path: pathlib.Path, shots: pathlib.Path, browser=None, written=None):
    """单独跑无脚本上下文（兼容旧 API）。browser 给定时在共享会话里执行。"""
    path, shots = pathlib.Path(path), pathlib.Path(shots)
    written = [] if written is None else written
    sess = get_session()
    timings = {}
    return sess.run(_run_nojs(browser or sess.browser, path.resolve().as_uri(), shots, written, [], timings))


def app_name_in(path: pathlib.Path, ua: str):
    """用给定 UA 打开，读 #wx-name（受限模式名称）；元素不存在返回 ''。"""
    path = pathlib.Path(path)
    sess = get_session()

    async def _go():
        ctx, pg, _, _ = await _new_page(sess.browser, path.resolve().as_uri(),
                                       dict(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, user_agent=ua))
        try:
            return (await pg.locator("#wx-name").inner_text()) if await pg.locator("#wx-name").count() else ""
        finally:
            await ctx.close()

    return sess.run(_go())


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


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="单文件 HTML 浏览器自动化验证")
    ap.add_argument("file")
    ap.add_argument("--shots", default="shots")
    ap.add_argument("--fast", action="store_true", help="只跑桌面 + 手机（迭代微调用；交付前跑默认的完整模式）")
    ap.add_argument("--jobs", type=int, default=0, help="并发上下文数（默认：完整模式 7，快速模式 2）")
    ap.add_argument("--json", action="store_true", help="输出结构化 JSON 摘要（含每个上下文的耗时与布局告警）")
    a = ap.parse_args(argv)
    t0 = time.time()
    try:
        fails = verify(pathlib.Path(a.file), pathlib.Path(a.shots), mode="fast" if a.fast else "full", jobs=a.jobs or None)
    except Exception as e:      # noqa: BLE001 - 会话/Edge 不可用 → 退出码 2（与旧版一致）
        print(f"SKIP: Edge 不可用: {e}")
        close_session()
        return 2
    elapsed = time.time() - t0        # 只算验证本体；浏览器关闭/冷启不摊到用户头上
    t_close = time.time()
    close_session()
    close_s = time.time() - t_close
    if len(fails) == 1 and fails[0].startswith("SKIP"):
        print(fails[0]); return 2
    if a.json:
        print(json.dumps({"file": str(a.file), "ok": not fails, "elapsed_s": round(elapsed, 2), "teardown_s": round(close_s, 2),
                          "mode": "fast" if a.fast else "full",
                          "failures": fails, "warnings": LAST_REPORT.get("warnings", []),
                          "timings": LAST_REPORT.get("timings", {}),
                          "contact_sheet": str(pathlib.Path(a.shots) / "contact-sheet.jpg")}, ensure_ascii=False, indent=2))
        return 1 if fails else 0
    for f in fails:
        print("  FAIL", f)
    for w in LAST_REPORT.get("warnings", [])[:20]:
        print("  WARN", w)
    sheet = pathlib.Path(a.shots) / "contact-sheet.jpg"
    slow = LAST_REPORT.get("timings", {})
    detail = " ".join(f"{k} {v}s" for k, v in sorted(slow.items(), key=lambda kv: -kv[1])[:3])
    print(f"验证 {pathlib.Path(a.file).name}: {'通过' if not fails else f'{len(fails)} 项失败'}（{elapsed:.1f}s{'；' + detail if detail else ''}）截图 {a.shots}")
    if sheet.exists():
        print(f"拼图: {sheet}  ← 看这一张即可，需要细节再读单张")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
