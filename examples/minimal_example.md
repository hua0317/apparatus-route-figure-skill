# 最小调用示例（示意，非正式案例结果）

> 本示例使用一段**合成的**工艺描述（与平台正式案例无关），演示从输入到交付的完整
> 调用流程。所有输出均为示意输出。

## 输入

`/input/case.json`（节选）：

```json
{
  "case_id": "demo-fixture-001",
  "task": "依据 methods.txt 绘制实验装置流程图，交付可编辑 SVG、PNG、PDF。",
  "output_contract": ["figure_svg", "figure_png", "figure_pdf",
                      "figure_spec", "check_report", "export_report"]
}
```

`/input/methods.txt`（合成材料）：

```
实验装置由进料罐、计量泵、管式反应器和冷凝器依次串联组成。氮气经减压阀进入反应器。
反应温度控制在350摄氏度。产物经冷凝器收集，尾气排空。操作步骤：第一步启动计量泵进料；
第二步升温至350摄氏度反应；第三步冷凝收集产物。
```

## 调用方式

```bash
SK=/skills/weekly-skill            # 本地开发时为 SKILL.md 所在目录
# 1. 解析案例（同时写 stub result.json 与答案骨架）
python $SK/scripts/inspect_case.py --case /input/case.json --input /input \
    --outdir /app/work/parsed --output /app/output --answers /app/work/answers.json
# 2. （Agent）据 texts/methods.txt.txt 写出 /app/work/figure_spec.json
# 3. 渲染
python $SK/scripts/svg_render.py --spec /app/work/figure_spec.json \
    --out /app/output/figure.svg --meta /app/work/layout.json --font "Noto Sans CJK SC"
# 4. 机器核对（硬门禁）
python $SK/scripts/check_figure.py --spec /app/work/figure_spec.json \
    --svg /app/output/figure.svg --meta /app/work/layout.json \
    --parsed /app/work/parsed --outdir /app/work/check
# 5. 导出与校验
python $SK/scripts/export_figure.py --svg /app/output/figure.svg \
    --outdir /app/output --basename figure --dpi 300 \
    --font "Noto Sans CJK SC" --report /app/work/export_report.json
# 6. 组装 result.json
python $SK/scripts/build_result.py --case /input/case.json \
    --answers /app/work/answers.json --outdir /app/output \
    --include /app/work/figure_spec.json --include /app/work/layout.json \
    --include /app/work/check/check_report.json --include /app/work/export_report.json
```

## 示意输出（示例标记）

对上面的合成输入，本 Skill 在开发机上实跑得到（以下为真实运行的示意结果）：

- `figure.svg`：960×466 画布，6 节点（进料罐/计量泵/管式反应器/冷凝器/产物收集/尾气
  排放）、5 条带箭头连线（liquid/gas/material/waste 四种线型）、3 枚步骤编号徽章、
  自动图例 9 项；分层 group 与 data-source 属性齐全。
- `figure.png`：3000×1456 px（300 dpi，cairosvg 后端），无 dpi_shortfall。
- `figure.pdf`：1 页矢量，`%PDF` 头校验通过。
- `check_report.json`：`status=pass`，errors=0。
- `result.json`：`case_id=demo-fixture-001`，`status=success`，`output_contract`
  六个字段全部填充（SVG/spec/报告经 `@file:` 内联）。

若把某条 `source.quote` 改成材料中不存在的句子，check_figure.py 退出码变 1 并报
"source quote NOT found verbatim"——这是硬门禁生效的表现（见 docs/failure_modes.md
的回归题集）。
