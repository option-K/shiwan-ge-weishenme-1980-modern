# 1980 年版《十万个为什么》现代电子化典藏版

基于 1980 年上海少年儿童出版社第四版《十万个为什么》（**全套 14 册，1,919 篇，3,634 页**）打造的现代化阅读器、结构化知识精编库与多形态电子书生产流水线。

- **在线阅读（GitHub Pages）**：[https://option-k.github.io/shiwan-ge-weishenme-1980-modern/](https://option-k.github.io/shiwan-ge-weishenme-1980-modern/)
- **项目源码与精编数据**：[https://github.com/option-K/shiwan-ge-weishenme-1980-modern](https://github.com/option-K/shiwan-ge-weishenme-1980-modern)

本项目在开源项目 [mazingyu/shiwan-ge-weishenme-1980s](https://github.com/mazingyu/shiwan-ge-weishenme-1980s) 的原始扫描与基础 OCR 成果之上进行了系统性校勘、全量精编与多端工程重构。

---

## 相对原仓库的核心优化

1. **全套 14 册原书目录核校与遗漏篇目恢复（1,828 → 1,919 篇）**
   - 逐册对照 1980 第四版原书印刷目录扫描页与正文扫描页，通过声明式修复配置（`overrides/*.json`）**找回上游 OCR 遗漏、粘连或吞并的 91 篇完整原篇**，定稿全套 14 册 **1,919 篇**冻结目录。
2. **扫描级正文勘误与 1980 正字法保真（5,703 处校勘）**
   - 逐篇对照 3,634 页原书扫描件修复 OCR 错别字、跨页截断漏句、缺失公式/算式/化学式/上下标、注音符号乱码及正文残留图注/署名，并逐篇核补与纠偏原书篇末作者署名（如统一医学分册高频误识署名「倪逴」等）。
   - 严格保留 1980 年代合法历史用字与版刻旧称（如「象/好象」「那末」「粘」「成份」「公里」等），不做失真改写。
3. **全部插图逐张目视核验与图注重写（1,974 / 1,974 张，0 空图注）**
   - 全部 1,974 张原书插图均经人工/视觉逐张核验实际画面，清除 OCR 乱码与张冠李戴图注，补齐跨篇承前附图标注。
4. **全套 1,919 篇现代化知识精编（`enrichments/*.json`）**
   - **现代导读**：核心结论摘要、学科关键词标签、阅读分级（低龄友好 / 小学中高年级 / 初中进阶）。
   - **当代科学进展（1980 → 今）**：逐篇评估 1980 原文科学结论，标明「结论延续（408 篇）」「前沿拓展（1,061 篇）」「认知更新（450 篇）」。尤其在《医学（上/下）》两册中，针对 100 篇过时或高风险旧疗法/旧观点（如烫伤涂红紫药水、酸碱眼伤找中和液、冻伤搓揉、婴儿垫高睡姿等）作出清晰的现代循证医学修订。
   - **全书跨学科知识图谱（7,878 条跨卷互链）**：每篇提供 4 条经全套 1,919 篇目录校验的延伸阅读链接（跨学科互跳，0 断链），支持点击无缝跨册跳转与一键返回原篇。
   - **少儿亲子精编版 + 逐字注音**：每篇独立编写适合 6–10 岁亲子共读的 3 段式少儿版与启发提问；内置科普多音字词典的 `pypinyin` 逐字拼音，支持 1980 原文与少儿版一键开启。
5. **多形态阅读与出版流水线**
   - **Web 阅读器（`web/index.html`）**：零后端纯静态站点，支持全套 14 册书架、本册/全套检索、逐字拼音、字号、`注记:分层`、少儿版、书签与已读进度、单篇打印；本地离线版额外支持 **3,634 页 1980 原书扫描分屏对照**，在线公开版自动优雅隐藏扫描对照入口、无裂图。
   - **EPUB 3.0 电子书（本地可导全套 42 本）**：每册提供「现代典藏版」「逐字拼音版」「少儿亲子拼音版」，原生 `<ruby>` 注音，适配微信读书 / Apple Books / Kindle。
   - **印刷级带书签 PDF（本地可导全套 42 本）**：A5 纸书质感版式，100% 章节书签。

---

## 全 14 册精编总览

| 分册 | 篇数 | 扫描页数 | 正文校勘 | 插图/图注 | 当代科学（延续 / 拓展 / 更新） | 精编资产 |
| --- | ---: | ---: | ---: | ---: | :---: | --- |
| 动物（上） | 144 | 249 | 360 | 156 / 156 | 7 / 87 / 50 | `enrichments/动物_1.json` |
| 动物（下） | 145 | 236 | 595 | 146 / 146 | 11 / 78 / 56 | `enrichments/动物_2.json` |
| 植物（上） | 153 | 304 | 353 | 195 / 195 | 21 / 84 / 48 | `enrichments/植物_1.json` |
| 植物（下） | 153 | 275 | 332 | 201 / 201 | 26 / 92 / 35 | `enrichments/植物_2.json` |
| 物理（上） | 129 | 234 | 437 | 133 / 133 | 28 / 79 / 22 | `enrichments/物理_1.json` |
| 物理（下） | 133 | 227 | 463 | 120 / 120 | 33 / 78 / 22 | `enrichments/物理_2.json` |
| 化学（上） | 136 | 271 | 598 | 126 / 126 | 29 / 82 / 25 | `enrichments/化学_1.json` |
| 化学（下） | 121 | 235 | 372 | 112 / 112 | 34 / 64 / 23 | `enrichments/化学_2.json` |
| 数学 | 135 | 331 | 676 | 119 / 119 | 51 / 74 / 10 | `enrichments/数学_1.json` |
| 天文 | 137 | 308 | 311 | 134 / 134 | 49 / 67 / 21 | `enrichments/天文_1.json` |
| 气象 | 143 | 267 | 324 | 161 / 161 | 62 / 63 / 18 | `enrichments/气象_1.json` |
| 地学 | 125 | 275 | 198 | 167 / 167 | 26 / 79 / 20 | `enrichments/地学_1.json` |
| 医学（上） | 137 | 213 | 240 | 100 / 100 | 20 / 67 / 50 | `enrichments/医学_1.json` |
| 医学（下） | 128 | 209 | 444 | 104 / 104 | 11 / 67 / 50 | `enrichments/医学_2.json` |
| **全套合计** | **1,919** | **3,634** | **5,703** | **1,974 / 1,974** | **408 / 1,061 / 450** | **14 / 14 册** |

---

## 本地构建与电子书导出

本仓库 `main` 分支仅保存轻量源码、目录修正配置与精编数据（约 12 MB），不包含原书扫描 PDF、3,634 张原页扫描图及 42 本成品电子书；`gh-pages` 分支发布不含扫描页的轻量静态 Web 阅读器（约 84 MB）。

如需在本地重建完整离线阅读器（含原页对照）或导出 EPUB 3 / PDF（需本机已安装 `poppler` 提供 `pdftoppm`/`pdfinfo`；导出 PDF 另需 Chrome / Chromium）：

```bash
# 1. 创建 Python 虚拟环境并安装依赖
python3 -m venv .venv
.venv/bin/pip install pillow pypdf pypinyin pytest

# 2. 拉取上游底本、插图与原书 PDF（保存至 source/，已加入 .gitignore）
.venv/bin/python scripts/pipeline.py fetch --all-illus --all-pdfs

# 3. 构建标准化 14 册底座（含从 PDF 自动补裁 82 张插图）并生成离线 Web 数据包
.venv/bin/python scripts/pipeline.py prepare-base
.venv/bin/python scripts/pipeline.py build --no-merge

# 4. （可选）渲染某册的本地原书扫描图，用于「原页对照」分屏阅读
.venv/bin/python scripts/pipeline.py render-scans --vol 动物_1

# 5. 本地启动阅读器（也可直接双击打开 web/index.html）
python3 -m http.server 8765 --directory web

# 6. （可选）导出单册三种模式 EPUB 3 与带书签 PDF
.venv/bin/python scripts/pipeline.py export-epub --vol 动物_1 --all-modes
.venv/bin/python scripts/pipeline.py export-pdf --vol 动物_1 --all-modes

# 7. （可选）导出不含扫描页的公开静态 Web 包（用于 GitHub Pages）
.venv/bin/python scripts/pipeline.py export-public-web

# 8. 运行全套精编校验与自动化验收测试（未运行第 4/6 步也可直接通过）
.venv/bin/python scripts/pipeline.py validate --all
.venv/bin/pytest -v
```

---

## 目录结构

| 路径 | 说明 |
| --- | --- |
| `web/index.html`、`web/assets/` | 纯静态 Web 阅读器前端源码（HTML / CSS / JS）与 14 册封面 |
| `enrichments/*.json` | 全套 14 册 1,919 篇现代化精编结构化数据（导读、跨卷互链含目标标题、当代科学、少儿版、校勘与图注） |
| `overrides/*.json` | 对照 1980 原书印刷目录整理的声明式目录、漏篇恢复与补裁插图配置 |
| `scripts/` | 拉取、逐段/互链/移段校验、目录编号迁移、拼音注音、数据集构建、扫描渲染、PDF/EPUB 导出与公开 Web 打包工具 |
| `tests/test_swhy.py` | 拼音对齐、1980 正字法防误改、Colab 匹配与重映射、数据完整性、Web/EPUB/PDF 自动化验收测试 |
| `source/`、`web/scans/`、`dist/`、`work/` | 本地拉取与生成的底本、扫描页和电子书产物（均已加入 `.gitignore`，不入库） |

---

## 致谢与版权声明

- **上游致谢**：本项目原始扫描底本与基础 OCR 文本基于开源项目 [mazingyu/shiwan-ge-weishenme-1980s](https://github.com/mazingyu/shiwan-ge-weishenme-1980s) 进行二次校勘与现代化优化；阅读器交互布局参考了微博 `@tombkeeper` 分享的群友 `@ActionKnows-` 作品灵感。
- **版权归属**：1980 年第四版《十万个为什么》原书文字与插图版权归原著作者及上海少年儿童出版社所有；本仓库 `LICENSE`（MIT）仅适用于本项目原创软件代码、阅读器前端、流水线脚本与原创精编评注内容。
- **使用范围与下架通道**：本项目仅用于个人学习、家庭亲子科普阅读、历史科普文献校勘与技术研究展示，严禁任何形式的商业使用或二次盈利分发。若原书版权方或相关权利人认为本项目在线展示内容侵犯了您的合法权益，请通过本仓库 [GitHub Issues](https://github.com/option-K/shiwan-ge-weishenme-1980-modern/issues) 联系，核实后将第一时间配合移除相关内容。
