# apparatus-route-figure — 实验装置与技术路线图 Skill

依据科研材料（装置清单、装配说明、工艺描述、论文方法段）生成或编辑**实验装置图、
带编号流程图、材料流向图、技术路线图**，交付分层可编辑 SVG、300 dpi PNG、矢量 PDF、
结构化中间表示（IR）、机器核对报告与来源/修改记录。

## 方法概述

```
材料文本 ──(Agent 科学判断)──> figure_spec.json (IR: 实体/连接/步骤/阶段 + 逐字来源)
                                   │
        svg_render.py (确定性布局) ▼
                              figure.svg (分层、纯文本、带来源属性)
                                   │
        check_figure.py (硬门禁)  ▼   通过才允许继续
        export_figure.py         figure.png (≥300 dpi) + figure.pdf + 校验报告
                                   │
        build_result.py           /app/output/result.json (按 output_contract)
```

设计要点：科学判断与几何布图分离；每个图面元素可追溯到材料逐字引文；图例由实际使用
的样式自动生成；导出结果经机器校验；所有失败路径诚实降级并写入 `uncertainties`。
详见 `docs/failure_modes.md`。

## 依赖与安装

- Python 3.9+，脚本仅用标准库。
- PDF 文本提取（可选，按序探测）：`pdftotext`（poppler）、PyMuPDF、pypdf。
- 导出后端（可选，按序探测）：`rsvg-convert`、`inkscape`、Python 包 `cairosvg`；
  三者全无时自动改用 `scripts/mpl_export.py`（matplotlib 重绘，scientific-python
  环境基本必有）；PNG 另有 `pdftoppm` 栅格化兜底。全部不可用则只交付 SVG 并如实声明。
- 中文字体：环境中任一 CJK 字体（Noto Sans CJK SC / Source Han Sans / Microsoft YaHei
  等），用 `fc-list :lang=zh` 或平台 font-discovery 工具确认后传 `--font`。

## 调用步骤

完整流程见 `SKILL.md` 第 0–7 步；最小可运行示例（含示意输出）见
`examples/minimal_example.md`。编辑已有 SVG 的任务用 `scripts/svg_patch.py`
（声明式 patch，前后元素普查）。自查清单：`templates/checklist.md`。

## 适用范围与限制

- 适用：从左到右分层的装置/流程/流向/技术路线图；实体数十个以内效果最佳。
- 限制：目前仅 LR 布局（TB 请求会告警并按 LR 处理）；复杂环形布局会走顶部回路由线；
  扫描件材料依赖 Agent 的图像识读，引文定位精度下降；布局为规则网格风格，不追求
  美术化排版。
- 不含任何预制答案与正式案例内容；每次运行只处理当次实际输入。

## 独立复核与重绘

交付物支持第三方独立复核：用 `/app/output/figure_spec.json` 复跑
`python scripts/svg_render.py --spec figure_spec.json --out re.svg`，与交付的
`figure.svg` 逐字节比较（确定性布局，应完全相同）；`layout.json` 记录每节点坐标；
`check_report.json` 与 `export_report.json` 记录核对与导出校验的全过程。

## 维护

- 公开仓库：<https://github.com/hua0317/apparatus-route-figure-skill>
- 版本 1.3.1（2026-12）：note 数值核对默认降为 warning（真实案例参数常由多句拼合，
  硬门禁会在预算内修不完），`--strict-notes` 恢复 error 级；其余同 1.3。
- 版本 1.3（2026-12）：check_figure 新增"note 标注数值必须命中来源引文"硬性核对；
  图元库新增 start/end 起止符（终止条件表达）；svg_patch 新增 `--inspect` 元素清单；
  新增 docs/glyph_spec.md 图元规范；SKILL.md 加预算快速通道；selfcheck 扩展至 14 项。
- 版本 1.2（2026-12）：长链自动折行布局（超宽流程图折成多行，跨行连接用编号续接
  圆符，`max_row_width` 可调、`wrap:false` 可关），避免超宽长条图。
- 版本 1.1（2026-12）：新增 matplotlib 导出兜底（mpl_export.py）、PDF 连字符/连字
  容错匹配、引文取材指引强化；selfcheck 扩展至 11 项。
- 版本 1.0（2026-12）：首个提交版本。复验脚本行为：`python scripts/selfcheck.py`
  （正例 + 负例 + 保源编辑 + 导出兜底，应全部 PASS）。
