# 图元规范（glyph specification）

本规范是本 Skill 全部图稿的统一图元约定；svg_render.py 的 KIND_STYLE / FLOW_STYLE
是其唯一实现来源，图例由渲染器按下表自动生成。评审或复用者改图时应保持同一约定。

## 节点图元（实体类型 → 形状/配色）

| kind | 形状 | 填充 | 描边 | 用途 |
|-|-|-|-|-|
| equipment / unit / apparatus | 圆角矩形 | #E8F1FB | #1F5FA8 | 设备、装置单元 |
| step / method / process | 直角矩形 | #FFFFFF | #333333 | 工艺步骤、方法 |
| material / feed / input | 椭圆 | #F4F4F4 | #555555 | 进料、输入物料 |
| product / output | 椭圆 | #E7F6E7 | #2E8B2E | 产物、输出 |
| waste | 椭圆 | #FDECEA | #C0392B | 废料、废物出口 |
| control / measurement | 圆形 | #FFF4D6 | #9A8A00 | 控制点、测量仪表 |
| decision | 菱形 | #FFF4D6 | #9A8A00 | 判断分支 |
| milestone / stage | 直角矩形 | #F0E8FB | #6A3DB5 | 里程碑、阶段目标 |
| start | 胶囊形 | #E7F6E7 | #2E8B2E | 流程起点 |
| end / terminator | 胶囊形 | #FDECEA | #C0392B | 流程终止条件 |

节点 `note` 用于标注材料给定的参数（温度、压力、流量、规格）；note 中的每个数值
必须能在该实体的来源引文中找到（check_figure 硬性核对）。

## 连线图元（流向 → 线型/颜色）

| flow | 颜色 | 线型 | 用途 |
|-|-|-|-|
| material | #1F5FA8 实线 | 2.2px | 一般物料流 |
| liquid | #2E8B2E 实线 | 2.2px | 液体流 |
| gas | #0E8FA3 实线 | 2.2px | 气体流 |
| energy / heat | #C0392B 实线 | 2.2px | 能量流 |
| information / signal | #666666 虚线 6,4 | 1.6px | 信息、信号、控制流 |
| recycle | #2E8B2E 虚线 7,4 | 2.0px | 回流、循环（自动走顶部回路） |
| waste | #C0392B 虚线 7,4 | 2.0px | 废料流 |

所有连线末端必须有箭头（marker-end）；方向 = 材料所述实际流向。跨行连接用编号
续接圆符（白底圆圈内数字，两端同号配对）。

## 布局约定

- 列 = 工艺/阶段先后顺序（显式 `stage` 或拓扑分层），列内 `lane` 分行表达并行支路。
- 链宽超过 `max_row_width`（默认 2200px）自动折行；技术路线图的 `phases` 在每列
  列首绘制阶段名带。
- 步骤编号为黑底白字圆徽章，钉在对应节点左上角，编号与正文顺序一致。
- 图例只含图面实际使用的图元，位置在图面左下方。
