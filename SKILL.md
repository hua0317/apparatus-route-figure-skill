---
name: apparatus-route-figure
description: >-
  依据科研材料（装置清单、装配说明、工艺描述、论文方法段）绘制实验装置图、带编号流程图、
  材料流向图与技术路线图。核心机制：先从材料中解析"实体—连接—步骤—流向"结构化中间表示
  （figure_spec.json，每个元素带逐字来源定位），再由确定性脚本布局渲染为分层可编辑 SVG，
  机器核对（实体可追溯、箭头方向、步骤编号、图例一致性、画布无重叠）作为硬性门禁，最后
  导出 300 dpi PNG 与矢量 PDF 并校验。也支持对输入 SVG 的保源编辑（source-preserving edit）。
  适用于"画装置图""画工艺流程""画技术路线""修改这张图"等指令，以及要求可编辑源文件、
  导出规范和来源核验的科研绘图任务。Use for apparatus diagrams, numbered process flows,
  material-flow arrows and technical-route maps with source-bound entities, deterministic
  layout, machine-checked correctness and editable SVG plus PNG/PDF export.
---

# 实验装置与技术路线图（先结构化、再布图、后自检）

## 用途与触发条件

当任务给出科研材料并要求完成**实验装置图、工艺流程图、材料流向图、技术路线图**的生成
或编辑时使用本 Skill。本 Skill 针对基础 Agent 绘图的六类典型失败——部件名称对不上材料、
连接凭空补齐、箭头方向反向、步骤编号与正文错位、图例与图面不一致、只有截图没有可编辑
源文件——把绘图拆成三段：

1. **结构化**：你从材料中解析出 figure_spec.json（中间表示，IR），每个实体/连接/步骤
   必须带逐字来源（source.file + source.quote）；
2. **布图**：确定性脚本把 IR 渲染为分层可编辑 SVG（同样的 IR 必得同样的图）；
3. **自检与导出**：核对脚本做硬门禁，导出脚本生成 PNG（300 dpi）与 PDF 并校验。

你只负责第 1 段的科学判断；第 2、3 段全部脚本化，不依赖手感。

## 输入与运行环境约定

- 案例输入：`/input/case.json` 与 `/input/task.md`；材料在 `/input/` 下。**实际文件是
  事实依据**，不要凭文件名或领域标签猜内容；材料缺失、无法判断、运行失败分别说明。
- 工作目录 `/app/work`；最终交付 `/app/output/result.json` 及其引用的全部产物。
- 本 Skill 脚本位于 SKILL.md 同级 `scripts/`（评测平台上为 `/skills/weekly-skill/scripts/`，
  下文记作 `$SK`）。脚本仅用 Python 3 标准库；PDF 文本提取按 pdftotext → PyMuPDF →
  pypdf 顺序探测，缺失时记录警告而非失败。
- 预算约定：第 1 步会立即写一份诚实的 stub `result.json`；此后任何阶段中断，交付仍合规。

## 标准流程

**快速通道（预算紧张时的最小路径）**：① inspect_case ② 写 figure_spec.json
③ svg_render ④ check_figure（必须 pass）⑤ export_figure ⑥ build_result。
六条命令缺一不可，其余为增强。命令中的 `$SK` 在评测环境替换为
`/skills/weekly-skill`。

### 0. 读题

读 `/input/task.md` 与 `/input/case.json`，记录：`case_id`、`output_contract` 字段、
要求的图类型（装置/流程/流向/技术路线/机制）、是否有**待修改的已有图件**（编辑模式）、
目标导出格式与尺寸。若 `output_contract` 或 task.md 指定了具体产物文件名/格式/尺寸，
以它为准命名与导出，并在 notes 中记录对应关系。任务说明与材料冲突时以实际材料为准，
冲突写入 `uncertainties`。

### 1. 解析案例（一条命令）

```bash
python $SK/scripts/inspect_case.py --case /input/case.json --input /input \
    --outdir /app/work/parsed --output /app/output --answers /app/work/answers.json
```

读 `/app/work/parsed/summary.json` 与 `materials.json`：确认材料清单、每个文件的角色
与提取文本位置（`texts/*.txt`，PDF 已转纯文本）。逐份阅读材料文本；长文档可按关键词
（装置、步骤、流程、apparatus、step、route）定位后跳读。位图材料请用自身图像能力查看。

### 2. 构建 figure_spec.json（核心科学判断，唯一非脚本环节）

把材料中的装置、步骤、流向、路线写成 `/app/work/figure_spec.json`。schema 见
`$SK/templates/figure_spec.example.json`，要点：

- `entities[]`：每个节点 `{id, label, kind, note?, stage?, lane?, source}`。
  - `label` 用材料中的原始名称，不要自造部件；`note` 放材料给定的参数（温度、压力、
    流量、规格），没有就不写；note 中的数值应能在该实体的 quote 中找到
    （check_figure 默认记 warning 并写入 uncertainties，加 `--strict-notes` 才判 error；
    参数由多句拼合时，把 quote 取为覆盖该数值的那一句）。
  - `kind` ∈ equipment|material|product|waste|control|decision|milestone|step|method|
    start|end（start/end 为胶囊形起止符，用于流程起点与终止条件）。
  - `source` = `{"file": "<材料文件名>", "locator": "<页码/句/段>", "quote": "<逐字片段>"}`；
    quote 必须**从 `parsed/texts/` 的提取文本中复制**（不要对照 PDF 页面凭视觉转写——
    换行连字符、连字、全半角差异会导致逐字匹配失败），长度建议 ≥8 字符、尽量不跨
    排版断行。核对脚本做空白归一化匹配，并对 PDF 连字符/连字做一次容错归一（命中
    降级匹配会出 warning）。材料无依据、但图面必需的元素，写
    `"source": {"origin": "inferred"}`——会被计数并列入警告，请尽量少用并准备好在
    notes 中解释。
- `connections[]`：`{id, from, to, flow, label?, source}`。只画材料支持的连接；
  方向 = 物料/能量/信息的实际流向；`flow` ∈ material|liquid|gas|energy|information|
  recycle|waste。回流、循环用 `recycle`（脚本自动走顶部回路由线）。材料没说的连接
  一律不画，宁可少连不可多连。
- `steps[]`：`{no, entity, text, source}`，编号与正文顺序逐条对应（核对连续性）。
- `phases[]`（技术路线图用）：`{stage, name}`，每个 stage 成为一列，列首绘制阶段名；
  给相应实体设置同名 `stage`。
- `figure_type`、`title`（取自任务或材料，不要自造夸大的标题）。

### 3. 渲染（确定性）

先探测可用的中文字体（`fc-list :lang=zh family | sort -u | head`，或平台
font-discovery 工具），把确认存在的字体名传给 `--font`（如 `Noto Sans CJK SC`、
`Microsoft YaHei`）；探测不到就用默认栈并在 `uncertainties` 说明。

```bash
python $SK/scripts/svg_render.py --spec /app/work/figure_spec.json \
    --out /app/output/figure.svg --meta /app/work/layout.json --font "<已确认字体>"
```

渲染失败（重复 id、连接指向未知实体）时修 spec 重跑。产物 SVG：分层
（layer-phases/edges/nodes/labels/legend）、纯 `<text>` 文本、每个元素带
`data-source-file`/`data-locator` 属性与 `<desc>` 来源引文，可直接编辑。
链路过宽（默认 >2200px，可用 spec 的 `max_row_width` 调整或 `"wrap": false` 关闭）
会自动折成多行，跨行连接用编号续接圆符表示，不会出现超宽长条图。

### 4. 机器核对（硬性门禁）

```bash
python $SK/scripts/check_figure.py --spec /app/work/figure_spec.json \
    --svg /app/output/figure.svg --meta /app/work/layout.json \
    --parsed /app/work/parsed --outdir /app/work/check
```

核对项：SVG 良构与可编辑性（无位图、无重复 id）、spec↔SVG 实体与连接端点一致
（抓反向箭头）、箭头有箭头头、**来源引文逐字命中材料文本**（抓编造证据）、图例与
实际使用的线型/图形一一对应、节点不出画布不重叠、步骤编号连续。退出码 1 = 有 error，
**必须修复后重跑**；warnings（如 inferred 元素、来源文件不可核）逐条写入
`uncertainties`。核对不通过时绝不把图当作正式结果。

### 5. 导出（PNG ≥300 dpi + PDF，带校验）

```bash
python $SK/scripts/export_figure.py --svg /app/output/figure.svg \
    --outdir /app/output --basename figure --dpi 300 \
    --font "<同第3步>" --report /app/work/export_report.json
```

后端按 rsvg-convert → inkscape → cairosvg 探测，三者全无时自动用
`scripts/mpl_export.py`（matplotlib 重绘本 Skill 自己的 SVG，scientific-python 环境
基本必有 matplotlib）兜底；PNG 失败时尝试 pdftoppm 从 PDF 栅格化。
报告记录真实后端、像素尺寸、PDF 页数与 dpi 是否达标；任何一项失败如实记录到
`uncertainties`，不要声称导出成功。导出后自行查看 PNG 预览确认中文不是方框——若为方框，
换用已确认存在的中文字体重跑第 3、5 步。

### 6. 编辑模式（任务要求修改已有图件时）

材料中带可编辑源文件（SVG）且任务是修改而非重绘时：

1. 照常执行第 1 步解析；先运行 `python $SK/scripts/svg_patch.py --inspect --in <输入SVG>`
   获取全部可寻址元素 id/标签/文本清单，不要盲猜 id。
2. 写 patch 文件 `/app/work/patch.json`（schema 见 svg_patch.py 文档字符串：
   set-text / set-attr / remove / comment，每个 edit 带 reason 与 source）。
3. 执行：

```bash
python $SK/scripts/svg_patch.py --in <输入SVG> --patch /app/work/patch.json \
    --out /app/output/figure_edited.svg --report /app/work/patch_report.json
```

4. 用 check_figure.py 的 `--svg` 指向编辑后文件核对（无 spec 时至少确认良构与无位图），
   再走第 5 步导出。patch_report.json 的前后元素普查证明未触及无关元素。

### 7. 组装结果

填充第 1 步生成的 `/app/work/answers.json` 骨架：`result` 按 `output_contract` 字段给值，
长内容（spec、SVG、报告）用 `"@file:/abs/path"` 引用由脚本内联，**不要手工粘贴长 JSON**；
`evidence` 放关键实体的来源定位；`uncertainties`/`human_confirm` 如实填写。然后：

```bash
python $SK/scripts/build_result.py --case /input/case.json \
    --answers /app/work/answers.json --outdir /app/output \
    --include /app/work/figure_spec.json --include /app/work/layout.json \
    --include /app/work/check/check_report.json --include /app/work/export_report.json
```

`layout.json`（每节点坐标与画布尺寸）一并交付，评审可据此复核布局并用同一份 spec
复跑 `svg_render.py` 得到逐字节相同的 SVG——这是"别人能复跑出同一张图"的直接证据。
最后按 `$SK/templates/checklist.md` 逐项自查。

### 7.5 重复运行一致性（运行稳定性要求）

同一案例重复运行必须产出**相同的 figure_spec**（实体集合、连接及其方向、步骤编号），
渲染与核对随之逐字节一致：写作式措辞允许随采样变化，图面结构不允许。若两次运行的
spec 有差异，先定位差异来源（阅读取舍变化），把判断固定在 spec 中再重跑，不要临场
增删实体或改箭头方向。

## 异常处置

- **材料文本提不出**（扫描件）：用自身图像/OCR 能力读图获取内容，quote 改为图纸中的
  可见文字，locator 写"图内标注"，并在 `uncertainties` 说明定位精度受限。
- **材料信息不足**（缺接口、缺参数、缺流向）：不臆造；只画有依据的元素，缺口列入
  `uncertainties` 与 `human_confirm`。
- **步骤顺序与图面冲突**：以正文顺序为步骤编号依据，冲突写入 `uncertainties`。
- **字体缺失/导出后方框**：换已确认字体重新渲染导出；仍失败则保留 SVG 源文件为主交付，
  在 `uncertainties` 声明导出降级。
- **导出后端全部不可用**：交付 SVG + check_report，result.status=partial 并说明。
- **画布溢出**：宽度超限默认已自动折行（续接圆符）；check 报告节点越界/重叠时，给实体
  显式指定 `stage`/`lane` 调整分列分行、缩短 label（参数移入 note）、或拆分为主图+局部图，
  并在 notes 说明拆分理由；不要缩小字号到不可读来硬塞。
- **预算紧张**：优先级 (1) inspect_case + stub，(2) figure_spec + SVG，(3) check 通过，
  (4) 导出，(5) build_result 与清单。

## 本 Skill 不做什么

- 不生成材料之外的实体、连接、参数与数值；不判断实验方案本身的科学合理性。
- 不做数据分析与数值拟合；不做论文排版与期刊格式适配。
- 不含任何预制答案；每次运行只处理当次案例实际提供的材料。

## 文件清单

- `scripts/inspect_case.py`：案例清点、材料文本提取、stub result.json 与答案骨架。
- `scripts/svg_render.py`：IR → 分层可编辑 SVG 的确定性布局渲染（含自动图例）。
- `scripts/check_figure.py`：硬门禁核对（可追溯性、方向、编号、图例、布局）。
- `scripts/export_figure.py`：SVG → PNG(300dpi)/PDF 的后端探测导出与导出校验。
- `scripts/mpl_export.py`：无 SVG 栅格化后端时的 matplotlib 重绘兜底（PNG+PDF）。
- `scripts/svg_patch.py`：对输入 SVG 的保源编辑（前后元素普查）。
- `scripts/build_result.py`：按 output_contract 组装 result.json。
- `scripts/selfcheck.py`：内置合成回归题集（正例 + 六类负例 + 保源编辑），验证脚本本身。
- `scripts/common.py`：UTF-8 JSON/文本读写工具。
- `templates/figure_spec.example.json`：IR schema 最小示例（示意，非正式案例）。
- `templates/checklist.md`：交稿自查清单。
- `examples/minimal_example.md`：最小调用示例（示意输出，非正式案例结果）。
- `docs/glyph_spec.md`：图元规范（节点形状、连线线型、配色、布局约定）。
- `docs/failure_modes.md`：基础 Agent 失败模式、对策与回归题集说明。
- `README.md`：使用与方法说明（依赖、调用步骤、适用范围、限制）。
