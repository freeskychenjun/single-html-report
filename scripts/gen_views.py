# -*- coding: utf-8 -*-
"""声明式视图规格 → views.html + business.js + template.html（P3）。

规格写在 views.json（见 docs/efficiency-10x-2026-12-12.md §7 与 examples/spec/views.json）：
- 顶层：views[]、可选 media[]、footer、subtitle、geo、title；
- 每个 view：{id, label, blocks[]}，block 类型 kpi / table / chart / map / figure / notes / steps / calc / raw；
- 生成期就把 payload 的 path 全部解析一遍——错的字段在这里报「views.json 第几个视图第几个块」，
  不会等到浏览器里变成红卡。

用法：
  python scripts/gen_views.py --spec examples/spec/views.json --payload examples/spec/payload.json --out build/spec
  python scripts/gen_views.py --spec views.json --payload payload.json --out build/spec --check   # 只校验，不写盘

输出到 --out：views.html、business.js、template.html；stdout 打印 JSON 摘要（含 media 列表，供 ship_report 组装 --media）。
"""
import argparse
import html as html_mod
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
SKELETON = ROOT / "templates" / "skeleton.html"
BLOCKS_JS = ROOT / "templates" / "blocks.js"

KINDS = ("kpi", "table", "chart", "map", "figure", "notes", "steps", "calc", "raw")
# notes.html 白名单：只允许排版标签，避免 agent 顺手写 <script>/<iframe>（单文件成果零外链）
TAGS_OK = {"p", "br", "strong", "b", "em", "i", "u", "small", "ul", "ol", "li", "span", "code", "div", "dl", "dt", "dd", "h3", "h4", "table", "thead", "tbody", "tr", "th", "td"}
ID_RE = re.compile(r"^[a-z][a-z0-9-]*$")
TAG_RE = re.compile(r"<\s*(/?)\s*([a-zA-Z][\w-]*)")
MEDIA_MIME = ("image/", "video/", "audio/")


class SpecError(Exception):
    """views.json 的问题：消息自带位置，直接给用户看。"""


# ---------------------------------------------------------------- 取值与校验
def get(obj, path):
    """按点号路径取值；路径为空返回原对象。"""
    if path in (None, ""):
        return obj
    cur = obj
    for part in str(path).split("."):
        if isinstance(cur, dict):
            if part not in cur:
                return None
            cur = cur[part]
        elif isinstance(cur, list):
            try:
                cur = cur[int(part)]
            except (ValueError, IndexError):
                return None
        else:
            return None
    return cur


def _where(vi, view, bi, b):
    kind = b.get("type", "?") if isinstance(b, dict) else "?"
    return f"views[{vi}]「{view.get('id', '?')}」.blocks[{bi}]({kind})"


def _scalar(v):
    return isinstance(v, (str, int, float)) and not isinstance(v, bool)


def validate(spec, payload, spec_dir: pathlib.Path | None = None) -> tuple[list[str], list[str]]:
    """返回 (errors, warnings)。errors 非空就不要生成。"""
    errs: list[str] = []
    warns: list[str] = []
    if not isinstance(spec, dict):
        return ["views.json 顶层必须是对象"], warns
    views = spec.get("views")
    if not isinstance(views, list) or not views:
        return ["views.json 缺 views[]（至少一个视图）"], warns

    seen_ids: list[str] = []
    media_decl: dict[str, dict] = {}
    for k, m in enumerate(spec.get("media") or []):
        if not isinstance(m, dict) or not m.get("id") or not m.get("path"):
            errs.append(f"media[{k}] 需要 id 与 path")
            continue
        if not str(m.get("mime", "")).startswith(MEDIA_MIME):
            errs.append(f"media[{k}]（{m['id']}）的 mime 必须是 image/ video/ audio/ 开头，收到 {m.get('mime')!r}")
        if m["id"] in media_decl:
            errs.append(f"media id「{m['id']}」重复")
        media_decl[m["id"]] = m
        if spec_dir is not None and not (spec_dir / m["path"]).is_file():
            errs.append(f"media「{m['id']}」的文件不存在：{m['path']}（相对 views.json 所在目录）")
    media_used: dict[str, str] = {}

    map_count = 0
    for vi, view in enumerate(views):
        if not isinstance(view, dict):
            errs.append(f"views[{vi}] 必须是对象")
            continue
        vid = view.get("id")
        if not isinstance(vid, str) or not ID_RE.match(vid):
            errs.append(f"views[{vi}].id 必须是小写字母开头的 id（只含 a-z0-9-），收到 {vid!r}")
            vid = f"view{vi}"
        if vid in seen_ids:
            errs.append(f"views[{vi}].id「{vid}」重复")
        seen_ids.append(vid)
        if not view.get("label"):
            errs.append(f"views[{vi}]（{vid}）缺 label（tab 上显示的文字）")
        blocks = view.get("blocks")
        if not isinstance(blocks, list) or not blocks:
            errs.append(f"views[{vi}]（{vid}）缺 blocks[]")
            continue

        for bi, b in enumerate(blocks):
            loc = _where(vi, view, bi, b)
            if not isinstance(b, dict):
                errs.append(f"{loc} 必须是对象")
                continue
            kind = b.get("type")
            if kind not in KINDS:
                errs.append(f"{loc} 的类型「{kind}」不认识（可用：{' / '.join(KINDS)}）")
                continue
            if kind == "map":
                map_count += 1
                if map_count > 1:
                    errs.append(f"{loc} 一个文档只能有一张地图（#map 是唯一的）")

            if kind == "kpi":
                items = b.get("items") or []
                if not items:
                    errs.append(f"{loc} 缺 items[]")
                for k, it in enumerate(items):
                    if not it.get("label"):
                        errs.append(f"{loc}.items[{k}] 缺 label")
                    if it.get("path"):
                        v = get(payload, it["path"])
                        if v is None:
                            errs.append(f"{loc}.items[{k}].path「{it['path']}」在 payload 里不存在")
                        elif not _scalar(v):
                            errs.append(f"{loc}.items[{k}].path「{it['path']}」不是标量（KPI 只能放单个数值/字符串）")
                    elif it.get("value") is None:
                        errs.append(f"{loc}.items[{k}] 需要 path 或 value")

            elif kind == "table":
                path = b.get("path")
                rows = get(payload, path) if path else None
                if not isinstance(rows, list):
                    errs.append(f"{loc}.path「{path}」在 payload 里不是数组")
                    continue
                if not rows:
                    errs.append(f"{loc}.path「{path}」是空数组（表格 0 行会被 verify 判失败）")
                cols = b.get("columns") or []
                if not cols:
                    errs.append(f"{loc} 缺 columns[]")
                for k, c in enumerate(cols):
                    if not (c.get("key") or c.get("path")):
                        errs.append(f"{loc}.columns[{k}] 需要 key")
                        continue
                    key = c.get("path") or c.get("key")
                    if rows and get(rows[0], key) is None:
                        errs.append(f"{loc}.columns[{k}].key「{key}」在「{path}」第一行里不存在（第一行的键：{sorted(rows[0])[:8]}）")

            elif kind == "chart":
                xs = b.get("x")
                labels = None
                if isinstance(xs, str):
                    labels = get(payload, xs)
                    if not isinstance(labels, list):
                        errs.append(f"{loc}.x「{xs}」在 payload 里不是数组")
                        labels = None
                elif isinstance(xs, dict) and xs.get("path"):
                    rows = get(payload, xs["path"])
                    if not isinstance(rows, list):
                        errs.append(f"{loc}.x.path「{xs['path']}」不是数组")
                    else:
                        labels = [get(r, xs.get("key", "x")) for r in rows]
                else:
                    errs.append(f"{loc}.x 必须是路径字符串或 {{path,key}}")
                if labels is not None and not labels:
                    errs.append(f"{loc}.x 是空数组")
                series = b.get("series") or []
                if not series:
                    errs.append(f"{loc} 缺 series[]")
                for k, s in enumerate(series):
                    sp = s.get("path")
                    if isinstance(sp, str):
                        arr = get(payload, sp)
                        if not isinstance(arr, list):
                            errs.append(f"{loc}.series[{k}].path「{sp}」不是数组")
                            continue
                    elif isinstance(sp, dict) and sp.get("path"):
                        rows = get(payload, sp["path"])
                        if not isinstance(rows, list):
                            errs.append(f"{loc}.series[{k}].path.path「{sp['path']}」不是数组")
                            continue
                        arr = [get(r, sp.get("key", "v")) for r in rows]
                    else:
                        errs.append(f"{loc}.series[{k}] 需要 path（字符串或 {{path,key}}）")
                        continue
                    if labels is not None and len(arr) != len(labels):
                        errs.append(f"{loc}.series[{k}]（{s.get('name') or sp}）有 {len(arr)} 个点，x 轴 {len(labels)} 个")

            elif kind == "map":
                if b.get("geo"):
                    geo = get(payload, b["geo"])
                    if not isinstance(geo, dict) or "features" not in geo:
                        errs.append(f"{loc}.geo「{b['geo']}」不是 GeoJSON（缺 features）")
                if b.get("points"):
                    pts = get(payload, b["points"])
                    if not isinstance(pts, list) or not pts:
                        errs.append(f"{loc}.points「{b['points']}」不是非空数组")
                    else:
                        lonk, latk = b.get("lonKey", "lon"), b.get("latKey", "lat")
                        for k, p in enumerate(pts[:3]):
                            if not isinstance(get(p, lonk), (int, float)) or not isinstance(get(p, latk), (int, float)):
                                errs.append(f"{loc}.points[{k}] 缺少数值型 {lonk}/{latk}")

            elif kind == "figure":
                mid = b.get("media")
                if not mid:
                    errs.append(f"{loc} 缺 media（= media[].id）")
                elif mid not in media_decl:
                    errs.append(f"{loc}.media「{mid}」没有在顶层 media[] 里声明")
                else:
                    if mid in media_used:
                        errs.append(f"{loc}.media「{mid}」已被 {media_used[mid]} 用过（同一媒体块只能挂一个元素）")
                    media_used[mid] = loc

            elif kind == "notes":
                h = b.get("html") or ""
                for m in TAG_RE.finditer(h):
                    if m.group(2).lower() not in TAGS_OK:
                        errs.append(f"{loc}.html 含不允许的标签 <{m.group(2)}>（白名单：{' '.join(sorted(TAGS_OK))}）")
                        break
                if not h and not b.get("text"):
                    errs.append(f"{loc} 需要 html 或 text")

            elif kind == "steps":
                if not (b.get("items") or []):
                    errs.append(f"{loc} 缺 items[]")

            elif kind == "calc":
                ins = b.get("inputs") or []
                outs = b.get("outputs") or []
                if not ins:
                    errs.append(f"{loc} 缺 inputs[]")
                if not outs:
                    errs.append(f"{loc} 缺 outputs[]")
                names = {i.get("id") for i in ins if i.get("id")}
                for k, i in enumerate(ins):
                    if not i.get("id") or not re.match(r"^[A-Za-z_$][\w$]*$", str(i.get("id"))):
                        errs.append(f"{loc}.inputs[{k}] 的 id 必须能当变量名（字母开头）")
                    if i.get("path") and get(payload, i["path"]) is None:
                        errs.append(f"{loc}.inputs[{k}].path「{i['path']}」在 payload 里不存在")
                for k, o in enumerate(outs):
                    if not o.get("formula"):
                        errs.append(f"{loc}.outputs[{k}] 缺 formula")
                        continue
                    for name in set(re.findall(r"[A-Za-z_$][\w$]*", str(o["formula"]))):
                        if name not in names:
                            errs.append(f"{loc}.outputs[{k}].formula 里的「{name}」不是 inputs 的 id（可用：{', '.join(sorted(names)) or '无'}）")

            if kind != "raw":
                for v in _strings(b):
                    if "</script" in v.lower() or "<!--" in v:
                        errs.append(f"{loc} 的文本里不能出现 </script 或 <!--（会截断内联脚本）")
                        break
    return errs, warns


def _strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _strings(v)


# ---------------------------------------------------------------- 生成 HTML
def esc(s):
    return html_mod.escape("" if s is None else str(s), quote=True)


def _h2(b):
    return f'      <h2 class="h2">{esc(b["heading"])}</h2>\n' if b.get("heading") else ""


def dom_id(view_id: str, i: int, b: dict) -> str:
    """该块交给 BLOCKS.render 的容器 id —— 生成器与 blocks.js 的唯一约定。"""
    return {"table": f"t-{view_id}-{i}", "chart": f"c-{view_id}-{i}",
            "figure": f"f-{view_id}-{i}", "map": "map"}.get(b["type"], f"b-{view_id}-{i}")


def block_html(view_id: str, i: int, b: dict) -> str:
    """每个 block 的静态外壳：容器 + 生成器与 blocks.js 约定的 id。"""
    vid, kind = view_id, b["type"]
    bid = dom_id(vid, i, b)
    if kind == "kpi":
        return f'      <div class="kpis" id="{bid}"></div>\n'

    if kind == "table":
        wrap = "tblwrap scroll" if b.get("scroll") else "tblwrap"
        cap = f'        <p class="note">{esc(b["caption"])}</p>\n' if b.get("caption") else ""
        return (f'      <div class="card">\n' + _h2(b) +
                f'        <div class="{wrap}"><table id="t-{vid}-{i}"></table></div>\n' + cap + '      </div>\n')

    if kind == "chart":
        return (f'      <div class="card">\n' + _h2(b) +
                f'        <div class="c" id="c-{vid}-{i}"></div>\n      </div>\n')

    if kind == "map":
        hint = f'        <span class="note">{esc(b["hint"])}</span>\n' if b.get("hint") else ""
        return ('      <div class="mapbar">\n'
                '        <button class="btn sm pri" data-base="高德卫星">卫星影像</button>\n'
                '        <button class="btn sm" data-base="高德街道">街道地图</button>\n'
                '        <button class="btn sm" id="fitAll">回到全图</button>\n' + hint + '      </div>\n'
                '      <div class="mapwrap"><div id="map"></div><div class="legend" id="legend"></div></div>\n')

    if kind == "figure":
        memset = {m.get("id"): m for m in b.get("_media") or []}
        mime = (memset.get(b.get("media")) or {}).get("mime", "image/webp")
        cap = f'        <p class="note">{esc(b["caption"])}</p>\n' if b.get("caption") else ""
        if mime.startswith("video/"):
            tag = (f'<video id="f-{vid}-{i}" playsinline webkit-playsinline x5-video-player-type="h5" '
                   f'x5-video-player-fullscreen="true" controls preload="metadata"></video>')
        elif mime.startswith("audio/"):
            tag = f'<audio id="f-{vid}-{i}" controls preload="none"></audio>'
        else:
            tag = f'<img class="fig" id="f-{vid}-{i}" alt="{esc(b.get("alt") or b.get("heading") or "")}" loading="lazy">'
        return f'      <div class="card">\n' + _h2(b) + '        ' + tag + '\n' + cap + '      </div>\n'

    if kind == "calc":
        ins, outs = b.get("inputs") or [], b.get("outputs") or []
        cells, fills = [], []
        for k, it in enumerate(ins):
            val = it.get("value")
            if val is None and it.get("path"):
                val = get(b.get("_payload") or {}, it["path"])
            if val is not None:
                fills.append(f'{it["id"]}={val}')
            cells.append(
                f'        <label style="display:grid;gap:6px;font-size:13px;color:var(--ink2)">'
                f'{esc(it.get("label") or it["id"])}（{esc(it.get("unit") or "")}）'
                f'<input type="number" inputmode="decimal" id="i-{vid}-{i}-{it["id"]}" '
                f'placeholder="{esc(it.get("placeholder") or "")}"'
                f'{"" if val is None else f" value=\"{esc(val)}\""} style="width:100%"></label>\n')
        btn = (f'        <button class="btn sm" data-fill="{vid}-{i}" data-values="{esc(";".join(fills))}" '
               f'style="justify-self:start">填入示例值</button>\n') if fills else ""
        out_html = "".join(
            f'        <div class="res note" id="o-{vid}-{i}-{k}" style="font-size:14px;color:var(--ink3);font-weight:400;margin:12px 0 6px">'
            f'{esc(o.get("placeholder") or "输入数值后显示结果")}</div>\n'
            for k, o in enumerate(outs))
        note = f'        <div class="note">{esc(b["note"])}</div>\n' if b.get("note") else ""
        return ('      <div class="card calc" id="' + bid + '">\n' + _h2(b) +
                '        <div class="row" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px;align-items:end;max-width:760px">\n'
                + "".join(cells) + btn + '        </div>\n' + out_html + note + '      </div>\n')

    if kind == "raw":
        return f'      <div id="{bid}">{b.get("html") or ""}</div>\n'

    # notes / steps：容器即可，内容由 BLOCKS 填
    return f'      <div class="card">\n' + _h2(b) + f'        <div id="{bid}"></div>\n      </div>\n'


def views_html(spec) -> str:
    parts = ["<!-- 由 scripts/gen_views.py 从 views.json 生成；要改内容请改 views.json，不要改这里 -->\n"]
    for vi, v in enumerate(spec["views"]):
        cls = "view charts on" if vi == 0 and any(b.get("type") == "chart" for b in v["blocks"]) else \
              ("view on" if vi == 0 else ("view charts" if any(b.get("type") == "chart" for b in v["blocks"]) else "view"))
        parts.append(f'\n<!-- ============ {esc(v.get("label"))} ============ -->\n')
        parts.append(f'<section class="{cls}" id="view-{v["id"]}">\n')
        for i, b in enumerate(v["blocks"]):
            parts.append(block_html(v["id"], i, b))
        parts.append('</section>\n')
    return "".join(parts)


# ---------------------------------------------------------------- 生成 business.js
def _js(spec) -> str:
    return json.dumps(spec, ensure_ascii=False, separators=(",", ":"))


def business_js(spec, media_sel: dict) -> str:
    lines = [
        "  /* 由 scripts/gen_views.py 从 views.json 生成；要改内容请改 views.json，不要改这里。",
        "     外壳已提供：$ $$ esc fmt nfmt b64blob bytes wgs2gcj toGCJ P HOOKS isMobile openDrawer closeDrawer；",
        "     BLOCKS 见 templates/blocks.js（视图块运行时）。ES2017：不用 ?. ?? #私有字段 lookbehind */",
        "  var VIEWS = " + json.dumps([{"id": v["id"], "label": v["label"]} for v in spec["views"]], ensure_ascii=False) + ";",
    ]
    if media_sel:
        lines.append("  /* MEDIA_SRC：媒体块 id → 目标元素 + MIME（进视图时才解码成 Blob URL） */")
        lines.append("  var MEDIA_SRC = {" + ", ".join(
            f"'{mid}': {{ sel: '{sel}', type: '{mime}' }}" for mid, (sel, mime) in media_sel.items()) + "};")
    else:
        lines.append("  var MEDIA_SRC = {};")
    lines.append("  var SPEC = " + _js(spec) + ";   /* views.json 原样，块数据都从这里读 */")
    lines.append("  function R(vi, bi) {")
    lines.append("    var v = SPEC.views[vi], b = v.blocks[bi];")
    lines.append("    BLOCKS.render(b, document.getElementById(b.dom), P, { view: v.id, index: bi });")
    lines.append("  }")
    for vi, v in enumerate(spec["views"]):
        lines.append(f"  HOOKS.{v['id']} = function () {{")
        for bi, b in enumerate(v["blocks"]):
            if b["type"] == "raw":
                if b.get("js"):
                    lines.append("    /* raw block 的内联脚本（生成器原样写入） */")
                    for ln in str(b["js"]).splitlines():
                        lines.append("    " + ln)
            else:
                lines.append(f"    R({vi}, {bi});")
        lines.append("  };")
    if any(b["type"] in ("chart", "map") for v in spec["views"] for b in v["blocks"]):
        lines.append("  HOOKS.resize = function () { BLOCKS.resize(); };")
    if any(b["type"] == "chart" for v in spec["views"] for b in v["blocks"]):
        lines.append("  /* 深色模式切换：图表颜色取自 CSS 变量，需重建 */")
        lines.append("  (function () { var mq = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)'); if (!mq) return;")
        lines.append("    var f = function () { BLOCKS.retheme(); };")
        lines.append("    if (mq.addEventListener) mq.addEventListener('change', f); else if (mq.addListener) mq.addListener(f); })();")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- 拼进骨架
def apply_skeleton(skel: str, views: str, blocks_js: str, biz: str, footer: str | None = None,
                   subtitle: str | None = None) -> str:
    t, n1 = re.subn(r"(<!-- VIEWS:START -->).*?(<!-- VIEWS:END -->)",
                    lambda m: m.group(1) + "\n" + views + "\n" + m.group(2), skel, flags=re.S)
    t, n2 = re.subn(r"(/\* BUSINESS:START \*/\n).*?(/\* BUSINESS:END \*/)",
                    lambda m: m.group(1) + blocks_js.strip("\n") + "\n" + biz.strip("\n") + "\n" + m.group(2), t, flags=re.S)
    if n1 != 1 or n2 != 1:
        raise SpecError(f"骨架标记异常：VIEWS 匹配 {n1} 次，BUSINESS 匹配 {n2} 次（骨架被改过？）")
    if footer:
        t, n3 = re.subn(r"数据来源：在此写明。", lambda m: esc(footer), t, count=1)
        if n3 != 1:
            raise SpecError("骨架页脚占位文案（数据来源：在此写明。）没找到")
    if subtitle:
        t = t.replace('<span data-meta="subtitle">单文件交互式成果</span>',
                      '<span data-meta="subtitle">' + esc(subtitle) + '</span>', 1)
    return t


# ---------------------------------------------------------------- 入口
def generate(spec_path, payload_path, out_dir, skeleton=SKELETON, blocks_js_path=BLOCKS_JS,
             footer=None, subtitle=None, write=True) -> dict:
    spec_path = pathlib.Path(spec_path)
    try:
        spec = json.loads(spec_path.read_text("utf-8-sig"))
    except json.JSONDecodeError as e:
        raise SpecError(f"{spec_path.name} 不是合法 JSON：第 {e.lineno} 行第 {e.colno} 列：{e.msg}") from None
    payload = json.loads(pathlib.Path(payload_path).read_text("utf-8"))

    errs, warns = validate(spec, payload, spec_path.parent)
    if errs:
        raise SpecError("；\n".join(errs[:12]) + (f"（共 {len(errs)} 条）" if len(errs) > 12 else ""))

    # figure 块生成时要知道 mime、calc 要知道默认值：把解析结果挂到副本上（不写回 views.json）
    spec = json.loads(json.dumps(spec))
    media_decl = {m["id"]: m for m in spec.get("media") or []}
    media_sel: dict[str, tuple[str, str]] = {}
    for v in spec["views"]:
        for i, b in enumerate(v["blocks"]):
            b["dom"] = dom_id(v["id"], i, b)   # 写进 SPEC，R() 按它取容器
            if b["type"] == "figure":
                b["_media"] = list(media_decl.values())
                media_sel[b["media"]] = (f"#f-{v['id']}-{i}", media_decl[b["media"]]["mime"])
            elif b["type"] == "calc":
                b["_payload"] = payload   # 只给生成 HTML 用，_clean() 会剔掉
    vh = views_html(spec)
    biz = business_js(_clean(spec), media_sel)
    skel = pathlib.Path(skeleton).read_text("utf-8")
    blocks_js = pathlib.Path(blocks_js_path).read_text("utf-8")
    if "</script" in blocks_js.lower():
        raise SpecError("templates/blocks.js 里出现 </script，会截断内联脚本")
    tpl = apply_skeleton(skel, vh, blocks_js, biz, footer=footer or spec.get("footer"),
                         subtitle=subtitle or spec.get("subtitle"))
    for bad in ("</script", "<!--"):
        if bad in biz:
            raise SpecError(f"生成的 business.js 里出现 {bad}（规格文本里有危险字符）")

    out = {}
    if write:
        out_dir = pathlib.Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        for name, text in (("views.html", vh), ("business.js", biz), ("template.html", tpl)):
            p = out_dir / name
            p.write_text(text, "utf-8", newline="\n")   # 固定 LF：Windows 默认会翻译成 CRLF
            out[name] = str(p)
    return {"ok": True, "views": len(spec["views"]),
            "blocks": sum(len(v["blocks"]) for v in spec["views"]),
            "media": [{"id": m["id"], "path": str((pathlib.Path(spec_path).parent / m["path"]).resolve()), "mime": m["mime"]}
                      for m in spec.get("media") or []],
            "warnings": warns, "files": out}


def _clean(spec):
    """去掉只给 HTML 生成用的内部键（_media/_payload），再序列化进 JS。"""
    def walk(o):
        if isinstance(o, dict):
            return {k: walk(v) for k, v in o.items() if not k.startswith("_")}
        if isinstance(o, list):
            return [walk(v) for v in o]
        return o
    return walk(spec)


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="views.json → views.html + business.js + template.html")
    ap.add_argument("--spec", required=True, help="views.json 路径")
    ap.add_argument("--payload", required=True, help="payload.json 路径（用于解析所有 path）")
    ap.add_argument("--out", default="build/spec", help="输出目录（默认 build/spec）")
    ap.add_argument("--skeleton", default=str(SKELETON))
    ap.add_argument("--blocks", default=str(BLOCKS_JS), help="blocks.js 运行时路径")
    ap.add_argument("--footer", help="页脚数据来源（默认取 views.json 的 footer）")
    ap.add_argument("--subtitle", help="页头副标题（默认取 views.json 的 subtitle）")
    ap.add_argument("--check", action="store_true", help="只校验，不写盘")
    ap.add_argument("--json", action="store_true", help="stdout 只输出 JSON 摘要")
    a = ap.parse_args(argv)
    try:
        r = generate(a.spec, a.payload, a.out, skeleton=a.skeleton, blocks_js_path=a.blocks,
                     footer=a.footer, subtitle=a.subtitle, write=not a.check)
    except SpecError as e:
        print(str(e))
        if a.json:
            print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False))
        return 2
    if a.json:
        print(json.dumps(r, ensure_ascii=False))
    else:
        print(f"OK：{r['views']} 个视图 / {r['blocks']} 个块" + ("" if a.check else f" → {a.out}"))
        for name, p in r["files"].items():
            print(f"  {name:14s} {p}")
        for m in r["media"]:
            print(f"  media  {m['id']}={m['path']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
