# 参考资料指针

- 调研与技术路线：精简版见仓库 `docs/design-notes.md`（完整调研笔记在作者本地，未入库）
- 设计文档：规则由来见 `docs/design-notes.md`

先例：作者同事做的一份交互式调研方案（1.33 MB，零外链，`PAYLOAD` 数据层 + Leaflet + vanilla JS，tab 式单页）——本骨架的外壳形态来源于它。

关键实测结论（2026-12）：
- 微信（安卓）点开 .html 附件 = 文件预览，剥离 `<script>` 且不应用 `<style>`，`<noscript>` 不渲染 → 预览模式只放提醒
- 安卓微信、iOS 微信、安卓 QQ、iOS QQ、Q空间 内置浏览器均为 X5/XWeb（Chromium 基线），限制一致：下载被拦、长按弹菜单、外链跳转、iOS 左上角返回直接关文件
- iOS 每标签页内存约 300–450 MB（经验值），视频单段 ≤ 30 MB 的由来

## 开发与发布

- 开发目录：本仓库（含 tests/）
- 安装目录：`~/.agents/skills/single-html-report`（发布产物，只读；各 agent 通过 junction 指向它）
- 改动流程：开发目录改 → `SHT_REQUIRE_BROWSER=1 python -m unittest discover -s tests -v` → `git commit` → `powershell -NoProfile -ExecutionPolicy Bypass -File publish.ps1 -Test`（先跑测试再发布，发布后逐文件 SHA-256 比对；`-WhatIf` 干跑）
- 规则由来的精简版见仓库 `docs/design-notes.md`；完整设计文档与调研在 作者本地笔记（仓库外）；第三方审查原文见 `docs/optimization-review-2026-12-09.md`

## GitHub

- 公开仓库：https://github.com/freeskychenjun/single-html-report（MIT）。公开的 `main` 只保存快照提交——开发历史的早期版本含真实水文数据，不得公开
- 同步：开发分支 `dev` 上提交后运行（本地没有 `main`：开发历史在 `dev`，快照在 `public`，`main` 只存在于远端） `powershell -NoProfile -ExecutionPolicy Bypass -File sync_public.ps1`（`-WhatIf` 干跑）；示例数据必须是合成数据（`make_synthetic_data.py`），真实资料一律不入库
