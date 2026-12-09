# 回归样例：修水水系成果示例

来自 2026-12 的 spike。**数据为合成示意**：河道线、站名、站码是公开基础地理信息；测站坐标已沿河道平移，水位/流量/降水由 `make_synthetic_data.py` 按真实量级参数化生成（seed 固定），不代表任何实测资料。用来验证 skill 的脚本与骨架没有退化。

结构：`views.html`（视图 HTML）+ `business.js`（业务段）→ `python examples/xiushui/make_template.py` 生成 `template.html`（由骨架 + 这两个片段拼成，**不要手改 template.html**）。

一条命令重建（在 skill 根目录执行）：

```
python scripts/build_single_html.py --template examples/xiushui/template.html --payload examples/xiushui/data/payload.json --geo examples/xiushui/data/rivers.geojson --media img-map=examples/xiushui/assets/map_overview.webp --media v-demo=examples/xiushui/assets/demo.mp4 --media a-demo=examples/xiushui/assets/demo.mp3 --title 修水水系成果示例 --version 0.6 --author 陈鋆 --out examples/xiushui/dist
```

然后：

```
python scripts/check_single_html.py examples/xiushui/dist/修水水系成果示例_v0.6_<日期>.html
python scripts/verify_single_html.py examples/xiushui/dist/修水水系成果示例_v0.6_<日期>.html --shots examples/xiushui/shots
```

数据来源：公开基础地理信息 + 合成数值（见上）。
