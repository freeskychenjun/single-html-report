# -*- coding: utf-8 -*-
"""从骨架生成示例模板：examples/xiushui/template.html = templates/skeleton.html + views.html + business.js。

示例不再自带外壳副本——外壳只在骨架里维护；改示例请改 views.html / business.js，然后运行：
  python examples/xiushui/make_template.py [--out 路径]
"""
import argparse, pathlib, re, sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SKEL = ROOT / "templates" / "skeleton.html"
FOOTER_SRC = "数据来源：河道与站名为公开基础地理信息；水位、流量、降水为合成示意数据（make_synthetic_data.py 生成），不代表实测资料。"


def make(out: pathlib.Path = HERE / "template.html") -> pathlib.Path:
    skel = SKEL.read_text("utf-8")
    views = (HERE / "views.html").read_text("utf-8").strip("\n")
    biz = (HERE / "business.js").read_text("utf-8").strip("\n")
    t, n1 = re.subn(r"(<!-- VIEWS:START -->).*?(<!-- VIEWS:END -->)", lambda m: m.group(1) + "\n" + views + "\n" + m.group(2), skel, flags=re.S)
    t, n2 = re.subn(r"(/\* BUSINESS:START \*/\n).*?(/\* BUSINESS:END \*/)", lambda m: m.group(1) + biz + "\n" + m.group(2), t, flags=re.S)
    if n1 != 1 or n2 != 1:
        raise SystemExit(f"骨架标记异常：VIEWS 匹配 {n1} 次，BUSINESS 匹配 {n2} 次")
    t, n3 = re.subn(r"数据来源：在此写明。", FOOTER_SRC, t, count=1)
    t = t.replace('<span data-meta="subtitle">单文件交互式成果</span>', '<span data-meta="subtitle">2024 年汛期</span>', 1)
    if n3 != 1:
        raise SystemExit("骨架页脚占位文案未找到")
    out.parent.mkdir(parents=True, exist_ok=True); out.write_text(t, "utf-8", newline="\n")   # 固定 LF：Windows 上 write_text 默认会翻译成 CRLF，导致与骨架字节不一致
    return out


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="由骨架生成示例模板"); ap.add_argument("--out", default=str(HERE / "template.html"))
    p = make(pathlib.Path(ap.parse_args().out))
    print(f"generated {p} ({p.stat().st_size:,} bytes)")
