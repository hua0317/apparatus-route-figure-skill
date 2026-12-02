# 交稿自查清单（每个案例运行后逐项过）

## 来源与正确性

- [ ] 每个实体的 `label` 与材料中的名称逐字一致（未自造部件名、未改名）。
- [ ] 每个连接都有材料依据；没有凭空补的管路/箭头。
- [ ] 箭头方向 = 材料所述的物料/能量/信息流向；回流用 `recycle` 单独标出。
- [ ] 步骤编号连续且与正文顺序逐条对应。
- [ ] `check_figure.py` 退出码 0（status=pass）；所有 warning 已写入 `uncertainties`。
- [ ] `inferred` 元素数量 minimal，且在 notes/uncertainties 中解释了必要性。

## 可编辑性与导出

- [ ] `figure.svg` 分层（layer-nodes/edges/...）、纯文本标签、无内嵌位图。
- [ ] 图例只包含图面实际使用的线型与图形，且二者一一对应。
- [ ] `figure.png` 像素宽度 ≥ 画布宽/96×300（export_report 无 dpi_shortfall）。
- [ ] `figure.pdf` header_ok 且页数 ≥1。
- [ ] 亲眼看过 PNG 预览：中文不是方框、无文字重叠、无断头箭头。
- [ ] 所用字体是环境中确认存在的字体，字体名记录在 export_report。

## 交付完整性

- [ ] `/app/output/result.json` 含 `case_id` 与 `output_contract` 全部字段。
- [ ] 长内容经 `@file:` 内联，无手工粘贴造成的截断/转义损坏。
- [ ] spec、layout.json、check_report、export_report（编辑模式另有 patch_report）
      已 `--include` 进 `/app/output/`。
- [ ] 用交付的 spec 复跑 svg_render.py，所得 SVG 与交付件逐字节一致（重绘可核验）。
- [ ] `evidence` 每条带来源文件与定位；`sources` 列出全部依赖材料。
- [ ] `status` 如实：success / partial / failed；partial 时已说明缺什么。
- [ ] 材料缺失、无法判断、运行失败分别说明，未混入结果字段。
