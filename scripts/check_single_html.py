# -*- coding: utf-8 -*-
"""单文件 HTML 静态自检。任一 ERROR → 退出码 1。

用法：python check_single_html.py 文件.html [--max-file-mb 30] [--max-video-mb 15]
"""
import argparse, pathlib, re, sys
from collections import namedtuple

Issue = namedtuple("Issue", ["level", "code", "message"])
SCRIPT_BLOCK = re.compile(r"<script([^>]*)>(.*?)</script>", re.S)
BUSINESS = re.compile(r"<script>\s*(\(function|/\*|'use strict'|\"use strict\")", re.S)


JS_KEYWORDS = {"return", "typeof", "case", "in", "of", "new", "delete", "void", "do", "else", "instanceof", "yield", "await", "throw"}
VENDOR = pathlib.Path(__file__).resolve().parent.parent / "vendor"


def js_split(js: str):
    """微型 JS 词法扫描：返回 (去掉字符串/模板/正则/注释的代码, 正则字面量内容列表)。
    正则内容单独保留，因为 lookbehind 检查要看它，而 ?. ?? 检查要看除它之外的代码。"""
    out, regexes, i, n, prev = [], [], 0, len(js), None   # prev: 'op' | 'word' | 'keyword' | 'operand'
    def ident(ch): return ch.isalnum() or ch in "_$"
    while i < n:
        ch = js[i]
        if ch in "'\"":
            q, j = ch, i + 1
            while j < n and js[j] != q:
                j += 2 if js[j] == "\\" else 1
            out.append('""'); i = min(j + 1, n); prev = "operand"; continue
        if ch == "`":
            j = i + 1
            while j < n and js[j] != "`":
                j += 2 if js[j] == "\\" else 1
            out.append('""'); i = min(j + 1, n); prev = "operand"; continue
        if ch == "/":
            if js.startswith("//", i):
                j = js.find("\n", i); j = n if j < 0 else j; out.append(" "); i = j; continue
            if js.startswith("/*", i):
                j = js.find("*/", i + 2); j = n if j < 0 else j + 2; out.append(" "); i = j; continue
            if prev in ("op", "keyword", None):
                j, in_cls = i + 1, False
                while j < n and (js[j] != "/" or in_cls):
                    if js[j] == "\\": j += 1
                    elif js[j] == "[": in_cls = True
                    elif js[j] == "]": in_cls = False
                    j += 1
                regexes.append(js[i + 1:j]); j += 1
                while j < n and ident(js[j]): j += 1   # flags
                out.append("//"); i = j; prev = "operand"; continue
            out.append("/"); prev = "op"; i += 1; continue
        if ident(ch) and not ch.isdigit():
            j = i
            while j < n and ident(js[j]): j += 1
            w = js[i:j]; out.append(w); prev = "keyword" if w in JS_KEYWORDS else "word"; i = j; continue
        if ch.isdigit():
            j = i
            while j < n and (ident(js[j]) or js[j] == "."): j += 1
            out.append("0"); prev = "operand"; i = j; continue
        if not ch.isspace():
            out.append(ch); prev = "operand" if ch in ")]}" else "op"
        else:
            out.append(ch)
        i += 1
    return "".join(out), regexes


def _strip_strings(js: str) -> str:
    return js_split(js)[0]


def _fingerprint(rel: str) -> str:
    try:
        return re.sub(r"\s+", "", (VENDOR / rel).read_text("utf-8")[:200])[:80]
    except OSError:
        return ""


def _business_scripts(html: str):
    """无 src、无 type（或 type=module/JS）的 script 块视为业务脚本。"""
    out = []
    for attrs, body in SCRIPT_BLOCK.findall(html):
        a = attrs.strip().lower()
        if "src=" in a or 'type="application/' in a or 'type="text/' in a:
            continue
        if len(body) > 100_000 and any(k in body[:5000] for k in ("Leaflet", "echarts", "ECharts", "zrender")):
            continue  # 内联库（Leaflet 约 147 KB、ECharts 约 1 MB）
        out.append(body)
    return out


def check(html: str, max_file_mb: float = 30, max_video_mb: float = 15):
    issues = []
    size = len(html.encode("utf-8"))
    # 外链：script[src]、资源元素 src/href、CSS url()
    for m in re.finditer(r'<script[^>]*\ssrc=["\']https?://[^"\']+', html):
        issues.append(Issue("ERROR", "EXT_LINK", f"外部脚本: {m.group(0)[:80]}"))
    no_script = SCRIPT_BLOCK.sub("", html)
    for m in re.finditer(r'<(img|link|iframe|video|audio|source|embed|object)\b[^>]*\s(?:src|href|data)=["\']https?://[^"\']+', no_script):
        issues.append(Issue("ERROR", "EXT_LINK", f"外部资源: {m.group(0)[:80]}"))
    for m in re.finditer(r"""\(\s*['"]?https?://[^)"'\s]+""", no_script):
        issues.append(Issue("ERROR", "EXT_LINK", f"CSS 外链: {m.group(0)[:80]}"))
    for m in re.finditer(r'<a\b[^>]*\shref=["\']https?://[^"\']+', no_script):
        issues.append(Issue("WARN", "EXT_LINK", f"文本外链（微信内点击会跳走）: {m.group(0)[:80]}"))
    # CSP
    csp = re.search(r'<meta http-equiv="Content-Security-Policy" content="([^"]*)"', html)
    if not csp:
        issues.append(Issue("ERROR", "NO_CSP", "缺少 CSP meta，无法自证离线"))
    elif "connect-src 'none'" not in csp.group(1):
        issues.append(Issue("ERROR", "CSP_CONNECT", "CSP 应含 connect-src 'none'"))
    # 基本标记
    if 'name="viewport"' not in html:
        issues.append(Issue("ERROR", "NO_VIEWPORT", "缺少 viewport meta"))
    for key in ("author", "version", "date"):
        if f'data-meta="{key}"' not in html:
            issues.append(Issue("ERROR", "NO_META", f"页脚缺少 data-meta=\"{key}\""))
    titles = re.findall(r"<title>(.*?)</title>", html, re.S)
    if not titles:
        issues.append(Issue("ERROR", "NO_META", "缺少 <title>"))
    elif not titles[0].strip():
        issues.append(Issue("ERROR", "NO_META", "<title> 为空"))
    for key in ("author", "version", "date"):
        if re.search(rf'data-meta="{key}">\s*<', html):
            issues.append(Issue("ERROR", "NONEMPTY_META", f"data-meta=\"{key}\" 的内容为空"))
    footer = re.search(r'<footer\b.*?</footer>', html, re.S)
    if footer and re.search(r"在此写明|在此填写|\bTODO\b|\bTBD\b|XXX", footer.group(0)):
        issues.append(Issue("ERROR", "PLACEHOLDER_TEXT", "页脚仍有占位文案（在此写明 / TODO 等）"))
    for js in _business_scripts(html):
        code = _strip_strings(js)
        if re.search(r"\becharts\s*\.", code) and _fingerprint("echarts/echarts.min.js") and _fingerprint("echarts/echarts.min.js") not in re.sub(r"\s+", "", html):
            issues.append(Issue("ERROR", "LIB_MISSING", "业务脚本用了 echarts 但产物未注入 ECharts（模板缺 {{ECHARTS_JS}} 或位置错误）"))
        if re.search(r"\bL\.(map|tileLayer|geoJSON|circleMarker|layerGroup)\s*\(", code) and "Leaflet 1." not in html:
            issues.append(Issue("ERROR", "LIB_MISSING", "业务脚本用了 Leaflet 但产物未注入（模板缺 {{LEAFLET_JS}}）"))
    for js in _business_scripts(html):
        code = _strip_strings(js)
        for m in re.finditer(r"(\b[A-Za-z_$][\w$]*)\s*=\s*L\.layerGroup\s*\(", code):
            if re.search(r"\b" + re.escape(m.group(1)) + r"\.getBounds\s*\(", code):
                issues.append(Issue("WARN", "LAYERGROUP_BOUNDS", f"{m.group(1)} = L.layerGroup() 没有 getBounds()（只在 featureGroup 上），fitBounds 会抛错整图空白"))
    # 高德底图是 GCJ-02：直接把原始几何喂给 Leaflet 的绘制入口，多半漏了转换（偏差约 500–700 m）
    for js in _business_scripts(html):
        code = _strip_strings(js)
        for m in re.finditer(r"\bL\.(geoJSON|polygon|polyline)\s*\(\s*([^)]{0,60})", code):
            arg = m.group(2).strip()
            if arg and not re.match(r"^(toGCJ|wgs2gcj)\s*\(", arg):
                issues.append(Issue("WARN", "GCJ_RAW_GEOMETRY", f"L.{m.group(1)}({arg.split(',')[0][:40]}…) 未经 toGCJ/wgs2gcj：高德是 GCJ-02，原始 WGS84 几何会偏 500–700 m"))
    # 视频用法
    for m in re.finditer(r"<video\b[^>]*>", html):
        tag = m.group(0)
        if re.search(r'src=["\']data:', tag):
            issues.append(Issue("ERROR", "VIDEO_DATA_URI", "视频不得用 data URI（iOS 卡顿），应 base64 script → Blob URL"))
        if "playsinline" not in tag:
            issues.append(Issue("ERROR", "NO_PLAYSINLINE", "<video> 缺少 playsinline（iOS 会强制全屏）"))
    # 业务脚本语法基线
    for js in _business_scripts(html):
        code, regexes = js_split(js)
        if re.search(r"\(\?<[=!]", code) or any(re.search(r"\(\?<[=!]", r) for r in regexes):
            issues.append(Issue("ERROR", "LOOKBEHIND", "业务脚本含 RegExp lookbehind（iOS < 16.4 不支持）"))
        s = code
        if re.search(r"\?\.[a-zA-Z_\[(]", s):
            issues.append(Issue("ERROR", "SYNTAX_ES2020", "业务脚本含可选链 ?.（ES2020），改为 ES2017 写法"))
        if re.search(r"\?\?[^?]", s):
            issues.append(Issue("ERROR", "SYNTAX_ES2020", "业务脚本含空值合并 ??（ES2020）"))
        if re.search(r"\bthis\.#", s):
            issues.append(Issue("ERROR", "SYNTAX_ES2020", "业务脚本含 class 私有字段 #x"))
    # dvh 回退
    if html.count("100dvh") > html.count("100vh"):
        issues.append(Issue("ERROR", "DVH_ONLY", "100dvh 必须有同样次数的 100vh 回退（老 XWeb 不支持 dvh）"))
    # 占位符残留
    left = re.findall(r"\{\{[A-Z_]+\}\}|__TOTAL__", html)
    if left:
        issues.append(Issue("ERROR", "PLACEHOLDER", f"未替换的占位符: {sorted(set(left))}"))
    # 预览模式外壳：只查外壳元素（header.hd / footer.ft / main / nav.tabbar），视图内的 <header> 小标题不管
    for pat in [r"<header\b[^>]*class=\"[^\"]*\bhd\b[^\"]*\"[^>]*>", r"<footer\b[^>]*class=\"[^\"]*\bft\b[^\"]*\"[^>]*>", r"<main\b[^>]*>", r'<nav\b[^>]*class="[^"]*\btabbar\b[^"]*"[^>]*>']:
        for m in re.finditer(pat, html):
            if "hidden" not in m.group(0):
                issues.append(Issue("ERROR", "NO_HIDDEN_SHELL", f"{m.group(0)[:50]} 需带 hidden（预览模式只显示提醒）"))
    if 'id="fallback"' not in html:
        issues.append(Issue("ERROR", "NO_HIDDEN_SHELL", "缺少 #fallback 预览提醒区块"))
    # 体积
    if size > max_file_mb * 1e6:
        issues.append(Issue("ERROR", "SIZE_FILE", f"文件 {size/1e6:.2f} MB 超过上限 {max_file_mb} MB"))
    for m in re.finditer(r'<script type="application/base64" id="([^"]+)" data-mime="(video/[^"]+)"[^>]*>([A-Za-z0-9+/=]+)</script>', html):
        raw = len(m.group(3)) * 3 / 4
        if raw > max_video_mb * 1e6:
            issues.append(Issue("ERROR", "SIZE_VIDEO", f"视频 {m.group(1)} 解码后约 {raw/1e6:.2f} MB 超过上限 {max_video_mb} MB（手机内存）"))
    return issues


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="单文件 HTML 静态自检")
    ap.add_argument("file"); ap.add_argument("--max-file-mb", type=float, default=30); ap.add_argument("--max-video-mb", type=float, default=15)
    a = ap.parse_args(argv)
    html = pathlib.Path(a.file).read_text("utf-8")
    issues = check(html, a.max_file_mb, a.max_video_mb)
    errs = [i for i in issues if i.level == "ERROR"]; warns = [i for i in issues if i.level == "WARN"]
    for i in issues:
        print(f"  [{i.level}] {i.code}: {i.message}")
    print(f"检查 {pathlib.Path(a.file).name}: {len(html.encode('utf-8'))/1e6:.2f} MB · ERROR {len(errs)} · WARN {len(warns)} → {'通过' if not errs else '未通过'}")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
