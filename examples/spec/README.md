# examples/spec —— 规格路线示例

只有两个文件加一个图片目录，没有任何业务 JS：

```
views.json    声明式视图规格：5 个视图 / 10 个块（kpi notes table figure | map | chart | table steps raw | calc）
payload.json  数据（stats / rivers / months / rain / flow / stations / daily / geo）
assets/       overview.png（figure 块用的媒体，构建时 base64 内嵌）
```

出成品：

```bash
python scripts/gen_views.py --spec examples/spec/views.json --payload examples/spec/payload.json --out build/spec
python scripts/ship_report.py --spec examples/spec/views.json --payload examples/spec/payload.json \
    --title "规格模式示例" --version 1.0 --author "示例" --out dist
```

`ship_report.py` 会把生成物写到 `dist/_spec/`（views.html / business.js / template.html），并自动把 `views.json` 里声明的媒体并以 `--media` 传下去。

改内容只改 `views.json`（加块、换字段路径）与 `payload.json`（换数据），**不要手改 `_spec/` 下的生成物**。

字段说明见 `docs/efficiency-10x-2026-12-12.md` §7 与 `scripts/gen_views.py` 顶部注释；块的具体渲染在 `templates/blocks.js`。

> 数据为合成示意：河长/流域面积为量级参考，水位流量为按真实量级参数化生成，不代表实测资料。
