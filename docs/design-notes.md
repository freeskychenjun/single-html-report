# single-html-report 规则由来（精简版）

这里只记每条规则的**为什么**，供维护者判断能否改动。

## 为什么是"单文件 + 规范 + 脚本自检"
- 作者同事的先例（一份 1.33 MB 的单 HTML 调研方案，`PAYLOAD` 数据层 + Leaflet + vanilla JS）证明可行；但 AI 现写的代码每次质量随机：spike 中 6 个 bug 全是运行时错误（隐藏容器里初始化地图缩到全球、Leaflet 层级盖住抽屉、jQuery 风格 `.text()` 静默失效……），静态检查一个都抓不到 → 质量底线 = 规范 + 静态自检 + 浏览器自动化验证三件套。
- 路线选择：A 全内嵌 base64（file:// 双击即开、微信直发）vs B 自引用 Range 按需加载（需 http）vs C 压缩 polyglot。成果类文件以 A 为主；B 留给几百 MB 视频的场景。

## 预览模式（微信/QQ 点开附件）只显示提醒
- 实测（安卓微信，诊断页确认）：文件预览组件**剥离 `<script>` 且不应用 `<style>`**，`<noscript>` 不渲染。所以 v0.4 尝试的"静态数据降级视图"在无样式下表格全乱，用户决定：**只留一条纯 HTML + 内联样式的提醒**，其余外壳（页头/main/页脚/tab/抽屉）用 HTML `hidden` 属性隐藏（UA 样式表保证，不依赖作者 CSS），head 一行脚本打 `js` 标记后由 CSS 显示。
- 发文件 = 只读版，发链接 = 完整版（内置浏览器 XWeb 完整运行）。

## 底图只有高德
- 实测对比：Esri 在中国境内标注为英文拼音（"Nanchang"）、只有县级以上、无河名、影像分辨率一般；高德卫星+路网有中文乡镇地名与道路编号。高德是 GCJ-02 → 矢量/站点经 `toGCJ`/`wgs2gcj` 转换后再叠（与独立参考算法一致到 1e-6°），**数据与显示保持 WGS84**。河名/站名/乡镇名一律用成果自身数据标，不指望底图。
- 高德瓦片接口非官方带 key 的 API，有变动风险：`tileerror` → `#offline` 横幅。

## 手机与 App 内置浏览器
- iOS 每标签页内存约 300–450 MB（经验值）；base64 解码峰值 ≈ 视频 ×3–4 → 单段视频 ≤ 15 MB、媒体合计 ≤ 20 MB、整文件 ≤ 30 MB（base64 膨胀 33% 后不超）。
- 安卓内核碎片化（Chrome / 厂商浏览器 / 微信 XWeb-X5）→ 业务 JS ES2017 语法基线（不用 `?.` `??` 私有字段 lookbehind），check 用小型 JS 词法扫描（区分字符串/模板/正则/注释）判定。
- 微信 / QQ / QQ空间 / TIM 共用 X5/XWeb，限制一致：下载被拦（→ 复制为主，`execCommand` 兜底）、长按菜单、外链跳转、iOS 左上角返回直接关文件（→ 页内必须有返回按钮）。
- 地图/图表在视图首次显示时初始化（隐藏容器尺寸为 0）；容器 `isolation:isolate` 防 Leaflet 窗格盖住抽屉；地图高度 = `100dvh − 外壳`（vh 回退成对写）。

## 表格只展示
- 用户 2026-12-09 决定：不做复制 / CSV / Excel 导出。原先的复制到剪贴板（`execCommand` 兜底）与 CSV 下载连同受限模式的下载引导一并移除，骨架少了一组工具函数和一处提示。

## “检查全绿、成品是坏的”这一类
下一轮审阅实测到三条，已修并各有回归：
1. **钩子抛错时 verify 仍判通过**：`CHECK_CANVAS` 只量“存在的元素”，钩子抛错后视图里既无 canvas 也无 leaflet 容器，断言全部落空。现在错误卡片带 `data-hook-error`，verify 断言其数量为 0；另加“有 `#map` 就必须有 `.leaflet-container`、有 `.c` 就必须有 canvas”，覆盖钩子静默失败。
2. **真实打印是空白**：`beforeprint` 触发时 print media 仍为 false、非当前视图仍 `display:none`，地图/图表在 0 宽容器里初始化。现在 beforeprint 先给 body 加 `printing` 类（规则写在 `@media print` 之外）并强制回流，再跑钩子与 resize。
3. **删掉 ECharts 后体积自述仍算 1.20 MB**：现在 `size_report` 按产物里实际存在的库标记计算，构建结束重写整句。

## 视觉核对的成本
- 一次真实任务（进贤县水库，deepseek-v4.1-flash）72 分钟里 42 分钟花在视觉迭代：verify 跑 4 次、自写 7 个截图脚本、逐张 read 21 张截图、微调 10 轮。所以 verify 结束时把全部截图拼成一张 `contact-sheet.jpg`（看一张），SKILL 规定只修阻断性问题、美观微调最多 2 轮。

## 体积与更新
- 数据与代码分离：`payload.json` 注入 `<!--PAYLOAD_START-->…<!--PAYLOAD_END-->`；更新只换数据块 + 版本递增（`--update`），代码不动。
- 示例模板由骨架生成（`make_template.py`），外壳只有一份，测试比对防分叉。

## 第三方审查
`docs/optimization-review-2026-12-09.md`（MiniMax M4）提出的 P0/P1/P2 共 22 条已全部处理；其取证方法可复用于回归。
