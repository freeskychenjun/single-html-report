# -*- coding: utf-8 -*-
"""把模板 + 数据 + 库 + 媒体组装成一个零外链的 HTML 文件。

组装：
  python build_single_html.py --template T.html --payload data.json [--geo rivers.geojson]
                               [--media id=path ...] --title 标题 --version 0.1 --author 作者 [--date YYYY-MM-DD] --out 目录
更新（只换数据块，不动代码）：
  python build_single_html.py --update 旧.html --payload 新.json [--geo G] --bump patch|minor --out 目录

模板占位符：{{LEAFLET_CSS}} {{LEAFLET_JS}} {{ECHARTS_JS}} {{PAYLOAD}} {{SIZE_INFO}}
           {{TITLE}} {{VERSION}} {{DATE}} {{AUTHOR}}
模板标记：  <!--PAYLOAD_START-->…{{PAYLOAD}}…<!--PAYLOAD_END-->   <!-- MEDIA:START --><!-- MEDIA:END -->（媒体块自动生成在中间）
"""
import argparse, base64, datetime, json, pathlib, re, sys
import html as html_mod


TRANSPARENT_PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
MIME = {".webp": "image/webp", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
        ".mp4": "video/mp4", ".m4v": "video/mp4", ".webm": "video/webm", ".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".ogg": "audio/ogg"}
PAYLOAD_START, PAYLOAD_END = "<!--PAYLOAD_START-->", "<!--PAYLOAD_END-->"
MEDIA_START, MEDIA_END = "<!-- MEDIA:START -->", "<!-- MEDIA:END -->"
VERSION_RE = re.compile(r"^(\d+)\.(\d+)$")
ROOT_VENDOR = pathlib.Path(__file__).resolve().parent.parent / "vendor"


def js_sanitize(s: str) -> str:
    """库/脚本文本里出现的 </script 一律转义，避免提前结束 script 块。"""
    return s.replace("</script", "<\\/script")


def leaflet_css(vendor_dir: pathlib.Path) -> str:
    css = (vendor_dir / "leaflet" / "leaflet.css").read_text("utf-8")
    for img in ["layers.png", "layers-2x.png"]:
        p = vendor_dir / "leaflet" / img
        data = base64.b64encode(p.read_bytes()).decode("ascii") if p.exists() else TRANSPARENT_PNG
        css = css.replace(f"url(images/{img})", "url(data:image/png;base64," + data + ")")
    css = css.replace("url(images/marker-icon.png)", "url(data:image/png;base64," + TRANSPARENT_PNG + ")")
    left = [u for u in re.findall(r"url\(([^)]*)\)", css) if not u.strip("\"' ").startswith(("data:", "#"))]
    if left:
        raise ValueError(f"leaflet.css 仍有非 data URI 引用: {left}")
    return css


def payload_json(payload: dict, meta: dict) -> str:
    """meta 并入顶层；'<' 转成 \\u003c，JSON 语义不变但不可能提前结束 script 块。"""
    full = {**payload, "meta": {k: meta[k] for k in ("title", "version", "date", "author")}}
    return json.dumps(full, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")


def media_block(media: dict):
    """返回 (媒体块 HTML, base64 总字符数)。每个文件只编码一次。"""
    out, b64_len = [], 0
    for mid, path in media.items():
        p = pathlib.Path(path)
        mime = MIME.get(p.suffix.lower()) or "application/octet-stream"
        b64 = base64.b64encode(p.read_bytes()).decode("ascii"); b64_len += len(b64)
        out.append(f'<script type="application/base64" id="{mid}" data-mime="{mime}">{b64}</script>')
    return "\n".join(out), b64_len


def lib_label(html: str) -> str:
    names = [n for rel, n in (("leaflet/leaflet.js", "Leaflet"), ("echarts/echarts.min.js", "ECharts")) if LIB_MARKERS[rel] in html]
    return " / ".join(names) or "无"


def size_info(lib_b: int, media_b: int, pay_b: int, label: str = "Leaflet / ECharts") -> str:
    return (f"本文件约 __TOTAL__：库代码（{label}）%.2f MB · 媒体 %.2f MB · 数据 %.0f KB · 其余为页面代码。"
            % (lib_b / 1e6, media_b / 1e6, pay_b / 1e3))


def build(template: str, payload: dict, geo, media: dict, meta: dict, vendor_dir: pathlib.Path) -> str:
    """返回完整 HTML 文本。payload/geo/media/meta 任一可为空，meta 需含 title/version/date/author。"""
    vendor_dir = pathlib.Path(vendor_dir)
    if not VERSION_RE.match(str(meta.get("version", ""))):
        raise ValueError(f"版本号格式应为 主.次，收到 {meta.get('version')!r}")
    if PAYLOAD_START not in template or PAYLOAD_END not in template:
        raise ValueError("模板缺少 PAYLOAD 标记（<!--PAYLOAD_START-->…<!--PAYLOAD_END-->）")
    payload = dict(payload or {})
    if "meta" in payload:
        raise ValueError("payload 顶层不得自带 meta 键（构建元数据专用，会覆盖你的数据）——改用其他名字，如 source")
    if geo is not None:
        payload["geo"] = geo
    pay = payload_json(payload, meta)
    lcss, ljs = leaflet_css(vendor_dir), (vendor_dir / "leaflet" / "leaflet.js").read_text("utf-8")
    ejs = (vendor_dir / "echarts" / "echarts.min.js").read_text("utf-8")
    media_html, media_b64_len = media_block(media or {})
    lib_b = len(lcss.encode("utf-8")) + len(ljs.encode("utf-8")) + len(ejs.encode("utf-8"))
    media_b = sum(pathlib.Path(p).stat().st_size for p in (media or {}).values())
    parts = {"LEAFLET_CSS": lcss, "LEAFLET_JS": js_sanitize(ljs), "ECHARTS_JS": js_sanitize(ejs), "PAYLOAD": pay,
             "SIZE_INFO": size_info(lib_b, media_b, len(pay.encode("utf-8"))),
             "TITLE": html_mod.escape(str(meta["title"]), quote=False), "VERSION": str(meta["version"]), "DATE": str(meta["date"]), "AUTHOR": html_mod.escape(str(meta["author"]), quote=False)}
    html = template
    if re.search(re.escape(MEDIA_START) + r"\s*" + re.escape(MEDIA_END), html):
        html = re.sub(re.escape(MEDIA_START) + r"\s*" + re.escape(MEDIA_END), lambda _m: MEDIA_START + "\n" + media_html + "\n" + MEDIA_END, html, count=1)
    elif media_html:
        raise ValueError("模板缺少 MEDIA 标记（<!-- MEDIA:START --><!-- MEDIA:END -->），媒体无处安放")
    for k, v in parts.items():
        html = html.replace("{{" + k + "}}", v)
    html = html.replace("__TOTAL__", "%.2f MB（其中 base64 媒体 %.2f MB）" % (len(html.encode("utf-8")) / 1e6, media_b64_len / 1e6))
    html = refresh_size_info(html)   # 按实际注入的库重算"库代码（…）X MB"，与体积构成一致
    left = re.findall(r"\{\{[A-Z_]+\}\}|__TOTAL__", html)
    if left:
        raise ValueError(f"模板占位符未被替换: {sorted(set(left))}")
    for mid in (media or {}):
        if f'id="{mid}"' not in html:
            raise ValueError(f"媒体 {mid!r} 未能写入产物（MEDIA 标记异常）")
    return html


_MEDIA_RE = re.compile(r'<script type="application/base64"[^>]*>(.*?)</script>', re.S)
_PAYLOAD_RE = re.compile(re.escape(PAYLOAD_START) + r"\s*<script[^>]*>(.*?)</script>\s*" + re.escape(PAYLOAD_END), re.S)


LIB_MARKERS = {"leaflet/leaflet.js": "Leaflet 1.", "leaflet/leaflet.css": ".leaflet-pane", "echarts/echarts.min.js": "Licensed to the Apache Software Foundation"}


def library_bytes(html: str, vendor_dir: pathlib.Path = ROOT_VENDOR) -> int:
    """按产物里**实际存在**的库计算体积：删掉 {{ECHARTS_JS}} 后不能再把 ECharts 计进去。"""
    total = 0
    for rel, marker in LIB_MARKERS.items():
        if marker in html:
            total += len((vendor_dir / rel).read_text("utf-8").encode("utf-8"))
    return total


def size_report(html: str, vendor_dir: pathlib.Path = ROOT_VENDOR) -> dict:
    lib = library_bytes(html, vendor_dir)
    media_b = sum(len(m) for m in _MEDIA_RE.findall(html))
    pm = _PAYLOAD_RE.search(html)
    pay_b = len(pm.group(1).encode("utf-8")) if pm else 0
    total = len(html.encode("utf-8"))
    return {"total_bytes": total, "lib_bytes": lib, "media_b64_bytes": media_b, "payload_bytes": pay_b, "code_bytes": max(total - lib - media_b - pay_b, 0)}


def bump_version(v: str, how: str) -> str:
    m = VERSION_RE.match(str(v).strip())
    if not m:
        raise ValueError(f"版本号格式应为 主.次，收到 {v!r}")
    ma, mi = m.groups()
    return f"{int(ma) + 1}.0" if how == "minor" else f"{ma}.{int(mi) + 1}"


def output_name(title: str, version: str, date: str) -> str:
    safe = re.sub(r'[?:*/\\<>|"：]', "_", title).strip()
    return f"{safe}_v{version}_{date.replace('-', '')}.html"


def write_out(html: str, title: str, version: str, date: str, out_dir: str) -> pathlib.Path:
    out = pathlib.Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    p = out / output_name(title, version, date); p.write_text(html, "utf-8", newline="\n")
    return p


def report(html: str, p: pathlib.Path) -> None:
    r = size_report(html)
    print(f"输出: {p}  {r['total_bytes']:,} bytes ({r['total_bytes']/1e6:.2f} MB)")
    print(f"  体积构成: 库 {r['lib_bytes']/1e6:.2f} MB | 媒体 base64 {r['media_b64_bytes']/1e6:.2f} MB | 数据 {r['payload_bytes']/1e3:.0f} KB | 页面代码 {r['code_bytes']/1e3:.0f} KB")


_VERSION_TAG_RE = re.compile(r'data-meta="version">v(\d+\.\d+)<')
_DATE_TAG_RE = re.compile(r'(data-meta="date">)(\d{4}-\d{2}-\d{2})(<)')


SIZE_INFO_RE = re.compile(r"本文件约 [^<]*?其余为页面代码。")


def refresh_size_info(html: str) -> str:
    """更新数据后重算"本文件约 X MB"自述。"""
    r = size_report(html)
    new = size_info(r["lib_bytes"], round(r["media_b64_bytes"] * 3 / 4), r["payload_bytes"], lib_label(html)).replace("__TOTAL__", "%.2f MB（其中 base64 媒体 %.2f MB）" % (r["total_bytes"] / 1e6, r["media_b64_bytes"] / 1e6))
    return SIZE_INFO_RE.sub(lambda _m: new, html, count=1) if SIZE_INFO_RE.search(html) else html


def meta_of(html: str) -> dict:
    m = _PAYLOAD_RE.search(html)
    if not m:
        return {}
    return json.loads(m.group(1)).get("meta", {})


def update_payload(old_html: str, payload: dict, bump: str, today: str, geo=None):
    """只替换 PAYLOAD 块并递增版本（块外仅 <title>、data-meta="version"、日期、体积自述变化）。
    省略 geo 时继承旧地理数据（传 {} 可清空）。返回 (新 html, 新版本, 新日期)。"""
    m = _PAYLOAD_RE.search(old_html)
    if not m:
        raise ValueError("PAYLOAD 标记缺失，无法就地更新")
    old_json = json.loads(m.group(1))
    old_meta = old_json.get("meta", {})
    vm = _VERSION_TAG_RE.search(old_html)
    old_ver = vm.group(1) if vm else str(old_meta.get("version", ""))
    new_ver = bump_version(old_ver, bump)
    new_meta = {"title": old_meta.get("title", ""), "version": new_ver, "date": today, "author": old_meta.get("author", "")}
    new_payload = dict(payload or {})
    if "meta" in new_payload:
        raise ValueError("payload 顶层不得自带 meta 键")
    if geo is not None:
        new_payload["geo"] = geo
    elif "geo" in old_json:
        new_payload.setdefault("geo", old_json["geo"])
    block = PAYLOAD_START + '\n<script type="application/json" id="payload">' + payload_json(new_payload, new_meta) + "</script>\n" + PAYLOAD_END
    html = old_html[:m.start()] + block + old_html[m.end():]
    html = re.sub(r"(<title>[^<]*?)v" + re.escape(old_ver) + r"([^<]*</title>)", lambda mm: mm.group(1) + "v" + new_ver + mm.group(2), html)
    html = re.sub(r'(data-meta="version">\s*)v' + re.escape(old_ver) + r"(\s*<)", lambda mm: mm.group(1) + "v" + new_ver + mm.group(2), html)
    html = _DATE_TAG_RE.sub(lambda mm: mm.group(1) + today + mm.group(3), html)
    return refresh_size_info(html), new_ver, today


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="组装/更新单文件 HTML")
    ap.add_argument("--template"); ap.add_argument("--payload", required=True); ap.add_argument("--geo")
    ap.add_argument("--media", action="append", default=[], help="id=path，可多次"); ap.add_argument("--title"); ap.add_argument("--version", default="0.1")
    ap.add_argument("--author", default=""); ap.add_argument("--date", default=datetime.date.today().isoformat()); ap.add_argument("--out", required=True)
    ap.add_argument("--update"); ap.add_argument("--bump", choices=["patch", "minor"], default="patch")
    a = ap.parse_args(argv)
    payload = json.loads(pathlib.Path(a.payload).read_text("utf-8"))
    geo = json.loads(pathlib.Path(a.geo).read_text("utf-8")) if a.geo else None
    media = dict(m.split("=", 1) for m in a.media)
    if a.update:
        old_html = pathlib.Path(a.update).read_text("utf-8")
        today = datetime.date.today().isoformat()
        html, ver, date = update_payload(old_html, payload, a.bump, today, geo)
        title = meta_of(html).get("title") or pathlib.Path(a.update).stem.split("_v")[0]
        report(html, write_out(html, title, ver, date, a.out))
        return 0
    meta = {"title": a.title, "version": a.version, "date": a.date, "author": a.author}
    html = build(pathlib.Path(a.template).read_text("utf-8"), payload, geo, media, meta, ROOT_VENDOR)
    report(html, write_out(html, a.title, a.version, a.date, a.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
