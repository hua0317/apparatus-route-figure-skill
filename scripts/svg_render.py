#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stage 3 - render a figure specification (IR) into a layered, editable SVG.

The figure spec is the structured intermediate representation the agent
extracts from the case materials (entities / connections / steps / phases,
each with a source locator). This renderer is deterministic: the same spec
always yields the same SVG, so results are reproducible and diffable.

Editability contract of the output SVG:
  * plain <text> elements (no outlined fonts, no embedded rasters);
  * semantic group layers: layer-phases, layer-edges, layer-nodes,
    layer-labels, layer-legend, layer-title;
  * every node is <g id="node-<entity_id>">, every edge
    <g id="edge-<conn_id>">, with data-source-file / data-locator
    attributes and a <desc> holding the verbatim source quote;
  * a single <style> block; colours and fonts are CSS variables so a
    reviewer can restyle the whole figure in one place.

Usage:
  python svg_render.py --spec /app/work/figure_spec.json \
      --out /app/output/figure.svg --meta /app/work/layout.json \
      [--font "Noto Sans CJK SC"]

Exit codes: 0 ok (warnings possible, written into --meta);
            2 spec structural error (duplicate id, unknown endpoint, ...).
"""
import json
import os
import sys
import xml.sax.saxutils as su

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import eprint, now_iso, read_json, write_json, write_text

FONT_STACK = '"{font}", "Noto Sans CJK SC", "Source Han Sans SC", "Microsoft YaHei", "SimHei", sans-serif'

KIND_STYLE = {
    # kind:        (shape,     fill,      stroke)
    "equipment":   ("rrect",   "#E8F1FB", "#1F5FA8"),
    "unit":        ("rrect",   "#E8F1FB", "#1F5FA8"),
    "apparatus":   ("rrect",   "#E8F1FB", "#1F5FA8"),
    "step":        ("rect",    "#FFFFFF", "#333333"),
    "method":      ("rect",    "#FFFFFF", "#333333"),
    "process":     ("rect",    "#FFFFFF", "#333333"),
    "material":    ("ellipse", "#F4F4F4", "#555555"),
    "feed":        ("ellipse", "#F4F4F4", "#555555"),
    "input":       ("ellipse", "#F4F4F4", "#555555"),
    "product":     ("ellipse", "#E7F6E7", "#2E8B2E"),
    "output":      ("ellipse", "#E7F6E7", "#2E8B2E"),
    "waste":       ("ellipse", "#FDECEA", "#C0392B"),
    "control":     ("circle",  "#FFF4D6", "#9A8A00"),
    "measurement": ("circle",  "#FFF4D6", "#9A8A00"),
    "decision":    ("diamond", "#FFF4D6", "#9A8A00"),
    "milestone":   ("rect",    "#F0E8FB", "#6A3DB5"),
    "stage":       ("rect",    "#F0E8FB", "#6A3DB5"),
    "start":       ("pill",    "#E7F6E7", "#2E8B2E"),
    "end":         ("pill",    "#FDECEA", "#C0392B"),
    "terminator":  ("pill",    "#FDECEA", "#C0392B"),
}
KIND_LABEL_ZH = {
    "equipment": "设备/单元", "unit": "设备/单元", "apparatus": "设备/单元",
    "step": "步骤", "method": "方法", "process": "步骤",
    "material": "物料(进)", "feed": "物料(进)", "input": "物料(进)",
    "product": "产物(出)", "output": "产物(出)", "waste": "废料出口",
    "control": "控制/测量", "measurement": "控制/测量", "decision": "判断",
    "milestone": "里程碑", "stage": "阶段",
    "start": "开始/起点", "end": "结束/终止", "terminator": "结束/终止",
}
FLOW_STYLE = {
    # flow:          (stroke,    dasharray, width)
    "material":     ("#1F5FA8", None,      2.2),
    "liquid":       ("#2E8B2E", None,      2.2),
    "gas":          ("#0E8FA3", None,      2.2),
    "energy":       ("#C0392B", None,      2.2),
    "heat":         ("#C0392B", None,      2.2),
    "information":  ("#666666", "6,4",     1.6),
    "signal":       ("#666666", "6,4",     1.6),
    "recycle":      ("#2E8B2E", "7,4",     2.0),
    "waste":        ("#C0392B", "7,4",     2.0),
}
FLOW_LABEL_ZH = {
    "material": "物料流", "liquid": "液体流", "gas": "气体流",
    "energy": "能量流", "heat": "能量流", "information": "信息/信号",
    "signal": "信息/信号", "recycle": "回流/循环", "waste": "废料流",
}

FONT_SIZE = 14
NOTE_SIZE = 11
NODE_PAD_X = 14
NODE_H = 46
COL_GAP = 90
ROW_GAP = 36
MARGIN = 30
TITLE_H = 40
PHASE_H = 30
MAX_CANVAS = 4000


def text_width(s, size):
    w = 0.0
    for ch in s:
        w += size if ord(ch) > 0x2E7F else size * 0.58
    return w


def wrap_label(label, size, max_w=170):
    """Wrap by explicit newlines first, then by width. Returns lines."""
    lines = []
    for raw in str(label).split("\n"):
        cur = ""
        for ch in raw:
            if text_width(cur + ch, size) > max_w and cur:
                lines.append(cur)
                cur = ch
            else:
                cur += ch
        lines.append(cur)
    return lines or [""]


def topo_ranks(ids, edges):
    """Longest-path layering. Recycle/backward edges are excluded so that
    backflows keep their target upstream (they are routed over the top)."""
    rank = {i: 0 for i in ids}
    forward = [e for e in edges
               if e.get("flow") != "recycle" and not e.get("backward")]
    changed = True
    rounds = 0
    while changed and rounds <= len(ids) + 2:
        changed = False
        rounds += 1
        for e in forward:
            a, b = e["from"], e["to"]
            if a in rank and b in rank and rank[b] < rank[a] + 1:
                rank[b] = rank[a] + 1
                changed = True
    return rank


def esc(s):
    return su.escape(str(s), {'"': "&quot;"})


def node_geometry(ent, rank):
    label_lines = wrap_label(ent.get("label", ent["id"]), FONT_SIZE)
    note = ent.get("note")
    note_lines = wrap_label(note, NOTE_SIZE) if note else []
    w = max([text_width(l, FONT_SIZE) for l in label_lines]
            + [text_width(l, NOTE_SIZE) for l in note_lines] + [80]) + 2 * NODE_PAD_X
    h = NODE_H + (len(label_lines) - 1) * (FONT_SIZE + 4) + len(note_lines) * (NOTE_SIZE + 3)
    return w, h, label_lines, note_lines


def render(spec, font="Noto Sans CJK SC"):
    warnings = []
    if spec.get("direction") == "TB":
        warnings.append("direction=TB requested; renderer currently lays out left-to-right (LR)")
    entities = spec.get("entities") or []
    conns = spec.get("connections") or []
    steps = spec.get("steps") or []
    phases = spec.get("phases") or []
    title = spec.get("title") or "Figure"
    if not entities:
        return None, None, ["spec has no entities; nothing to draw — "
                            "extract entities from the materials first"]

    ids = []
    for ent in entities:
        if not ent.get("id"):
            return None, None, ["entity without id"]
        if ent["id"] in ids:
            return None, None, ["duplicate entity id: %s" % ent["id"]]
        ids.append(ent["id"])
    ent_by_id = {e["id"]: e for e in entities}
    for c in conns:
        for ep in ("from", "to"):
            if c.get(ep) not in ent_by_id:
                return None, None, ["connection %s: unknown endpoint '%s'" % (c.get("id", "?"), c.get(ep))]

    # ranks: explicit stage wins, else topological
    ranks = topo_ranks(ids, conns)
    for e in entities:
        if isinstance(e.get("stage"), int):
            ranks[e["id"]] = e["stage"]
    max_rank = max(ranks.values()) if ranks else 0

    # geometry per node
    geo = {}
    for e in entities:
        w, h, ll, nl = node_geometry(e, ranks[e["id"]])
        geo[e["id"]] = {"w": w, "h": h, "label_lines": ll, "note_lines": nl}

    # columns
    cols = {}
    for e in entities:
        cols.setdefault(ranks[e["id"]], []).append(e)
    for r in cols:
        cols[r].sort(key=lambda e: (e.get("lane", 0), ids.index(e["id"])))

    col_w = {}
    for r, members in cols.items():
        col_w[r] = max(geo[e["id"]]["w"] for e in members)

    # ---- band (row) assignment: fold chains wider than max_row_w into
    # multiple rows; cross-band flows become numbered continuation
    # connectors instead of one unreadably wide strip
    max_row_w = spec.get("max_row_width") or 2200
    wrap_enabled = spec.get("wrap", True) is not False
    full_w = (sum(col_w.get(r, 120) for r in range(max_rank + 1))
              + COL_GAP * max_rank + 2 * MARGIN)
    bands = []
    if wrap_enabled and full_w > max_row_w:
        cur, cur_w = [], MARGIN
        for r in range(max_rank + 1):
            w = col_w.get(r, 120) + COL_GAP
            if cur and cur_w + w > max_row_w - MARGIN:
                bands.append(cur)
                cur, cur_w = [], MARGIN
            cur.append(r)
            cur_w += w
        if cur:
            bands.append(cur)
    else:
        bands = [list(range(max_rank + 1))]
    band_of_rank = {}
    for bi, band in enumerate(bands):
        for r in band:
            band_of_rank[r] = bi
    if len(bands) > 1:
        warnings.append("chain folded into %d rows (width %dpx > %dpx); "
                        "cross-row flows use numbered continuation connectors"
                        % (len(bands), full_w, max_row_w))

    BAND_GAP = 70
    CONNECT_GUTTER = 56 if len(bands) > 1 else 0  # room for continuation connectors
    y0 = MARGIN + TITLE_H + (PHASE_H if phases else 0)
    band_y0, band_h, col_x = {}, {}, {}
    ycur = y0
    for bi, band in enumerate(bands):
        band_y0[bi] = ycur
        x = MARGIN + CONNECT_GUTTER
        hmax = 0
        for r in band:
            col_x[r] = x
            x += col_w.get(r, 120) + COL_GAP
            if r in cols:
                total_h = (sum(geo[e["id"]]["h"] for e in cols[r])
                           + ROW_GAP * (len(cols[r]) - 1))
                hmax = max(hmax, total_h)
        band_h[bi] = hmax
        geo["__band_%d_w" % bi] = x - COL_GAP
        ycur += hmax + BAND_GAP
    for r, members in cols.items():
        y = band_y0[band_of_rank[r]]
        for e in members:
            g = geo[e["id"]]
            g["x"] = col_x[r] + (col_w[r] - g["w"]) / 2.0
            g["y"] = y
            y += g["h"] + ROW_GAP

    body_h = (band_y0[len(bands) - 1] + band_h[len(bands) - 1]) - y0
    used_flows = []
    for c in conns:
        f = c.get("flow", "material")
        if f not in used_flows:
            used_flows.append(f)
    used_kinds = []
    for e in entities:
        k = e.get("kind", "equipment")
        if k not in used_kinds:
            used_kinds.append(k)
    legend_h = 0
    legend_items = used_flows + used_kinds
    if legend_items:
        legend_h = 24 * len(legend_items) + 46

    width = int(max(geo.get("__band_%d_w" % bi, 0) for bi in range(len(bands)))
                + MARGIN + CONNECT_GUTTER)
    height = int(y0 + body_h + legend_h + MARGIN)
    if width > MAX_CANVAS or height > MAX_CANVAS:
        warnings.append("canvas %dx%d exceeds %dpx; consider more lanes/folding" % (width, height, MAX_CANVAS))

    step_by_entity = {}
    for s in steps:
        if s.get("entity") in ent_by_id:
            step_by_entity.setdefault(s["entity"], []).append(s.get("no"))
        else:
            warnings.append("step %s references unknown entity '%s'" % (s.get("no"), s.get("entity")))

    parts = []
    parts.append('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" '
                 'viewBox="0 0 %d %d" version="1.1">' % (width, height, width, height))
    parts.append('<desc>Generated by apparatus-route-figure skill from figure_spec.json; '
                 'deterministic layout; all text editable.</desc>')
    parts.append('<style><![CDATA[\n'
                 'text{font-family:%s;fill:#111;}\n'
                 '.node-label{font-size:%dpx;}\n'
                 '.node-note{font-size:%dpx;fill:#444;}\n'
                 '.phase-label{font-size:13px;font-weight:bold;fill:#333;}\n'
                 '.edge-label{font-size:11px;fill:#333;}\n'
                 '.title{font-size:18px;font-weight:bold;}\n'
                 '.legend-text{font-size:11px;}\n'
                 '.step-badge{fill:#333;}\n'
                 '.step-no{fill:#fff;font-size:11px;font-weight:bold;}\n'
                 ']]></style>' % (FONT_STACK.replace("{font}", font), FONT_SIZE, NOTE_SIZE))

    # arrow markers, one per flow colour
    parts.append('<defs>')
    marker_flows = used_flows or ["material"]
    for f in marker_flows:
        stroke, _, _w = FLOW_STYLE.get(f, ("#333333", None, 2.0))
        parts.append('<marker id="arrow-%s" viewBox="0 0 10 10" refX="9" refY="5" '
                     'markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
                     '<path d="M0,0 L10,5 L0,10 z" fill="%s"/></marker>' % (f, stroke))
    parts.append('</defs>')

    # title
    parts.append('<g id="layer-title"><text class="title" x="%d" y="%d">%s</text></g>'
                 % (MARGIN, MARGIN + 8, esc(title)))

    # phase bands
    if phases:
        parts.append('<g id="layer-phases">')
        ph_by_stage = {p.get("stage"): p.get("name", "") for p in phases}
        for r in range(max_rank + 1):
            if r not in cols:
                continue
            name = ph_by_stage.get(r, ph_by_stage.get(str(r), ""))
            py0 = band_y0[band_of_rank[r]]
            parts.append('<g id="phase-%d"><rect x="%.1f" y="%d" width="%.1f" height="%d" rx="4" '
                         'fill="#F7F7F7" stroke="#BBBBBB"/>'
                         '<text class="phase-label" x="%.1f" y="%d">%s</text></g>'
                         % (r, col_x[r] - 8, py0 - PHASE_H + 4, col_w[r] + 16, PHASE_H - 8,
                            col_x[r] + 4, py0 - PHASE_H + 24, esc(name)))
        parts.append('</g>')

    # edges
    parts.append('<g id="layer-edges">')
    for ci, c in enumerate(conns):
        f = c.get("flow", "material")
        stroke, dash, ew = FLOW_STYLE.get(f, ("#333333", None, 2.0))
        a, b = c["from"], c["to"]
        ga, gb = geo[a], geo[b]
        ra, rb = ranks[a], ranks[b]
        acx, acy = ga["x"] + ga["w"] / 2, ga["y"] + ga["h"] / 2
        bcx, bcy = gb["x"] + gb["w"] / 2, gb["y"] + gb["h"] / 2
        ba, bb = band_of_rank.get(ra, 0), band_of_rank.get(rb, 0)
        dash_attr = ' stroke-dasharray="%s"' % dash if dash else ""
        src = c.get("source") or {}
        cid = c.get("id", "%s-%s" % (a, b))
        cross_band = (ba != bb) and (a != b)
        if a == b:
            pts = [(ga["x"] + ga["w"], acy - 10), (ga["x"] + ga["w"] + 26, acy - 10),
                   (ga["x"] + ga["w"] + 26, acy + 10), (ga["x"] + ga["w"], acy + 10)]
        elif rb > ra and ba == bb:
            mx = (ga["x"] + ga["w"] + gb["x"]) / 2
            pts = [(ga["x"] + ga["w"], acy), (mx, acy), (mx, bcy), (gb["x"], bcy)]
        elif rb == ra:
            rx = max(ga["x"] + ga["w"], gb["x"] + gb["w"]) + 28
            pts = [(ga["x"] + ga["w"], acy), (rx, acy), (rx, bcy), (gb["x"] + gb["w"], bcy)]
        elif rb < ra and ba == bb:  # backward / recycle within one row
            top = min(ga["y"], gb["y"]) - 22
            pts = [(acx, ga["y"]), (acx, top), (bcx, top), (bcx, gb["y"])]
        else:
            pts = None  # cross-band: continuation connectors below

        edge_head = ('<g id="edge-%s" data-from="%s" data-to="%s" data-flow="%s" '
                     'data-source-file="%s" data-locator="%s"><desc>%s</desc>'
                     % (esc(cid), esc(a), esc(b), esc(f),
                        esc(src.get("file", "")), esc(src.get("locator", src.get("page", ""))),
                        esc(src.get("quote", ""))))
        if pts is not None:
            d = "M" + " L".join("%.1f,%.1f" % p for p in pts)
            parts.append(edge_head +
                         '<path d="%s" fill="none" stroke="%s" stroke-width="%.1f"%s '
                         'marker-end="url(#arrow-%s)"/></g>'
                         % (d, stroke, ew, dash_attr, f))
        else:
            # numbered continuation connector: stub out of the source,
            # stub into the target (arrow on the target stub only)
            n = str(ci + 1)
            sx = ga["x"] + ga["w"]
            tx = gb["x"]
            parts.append(edge_head +
                         '<path id="edge-%s-a" d="M%.1f,%.1f L%.1f,%.1f" fill="none" '
                         'stroke="%s" stroke-width="%.1f"%s/>'
                         '<circle cx="%.1f" cy="%.1f" r="10" fill="#FFFFFF" stroke="%s" '
                         'stroke-width="1.5"/>'
                         '<text class="edge-label" x="%.1f" y="%.1f" text-anchor="middle">%s</text>'
                         '<path id="edge-%s-b" d="M%.1f,%.1f L%.1f,%.1f" fill="none" '
                         'stroke="%s" stroke-width="%.1f"%s marker-end="url(#arrow-%s)"/>'
                         '<circle cx="%.1f" cy="%.1f" r="10" fill="#FFFFFF" stroke="%s" '
                         'stroke-width="1.5"/>'
                         '<text class="edge-label" x="%.1f" y="%.1f" text-anchor="middle">%s</text></g>'
                         % (esc(cid), sx, acy, sx + 26, acy, stroke, ew, dash_attr,
                            sx + 40, acy, stroke, sx + 40, acy + 4, esc(n),
                            esc(cid), tx - 26, bcy, tx, bcy, stroke, ew, dash_attr, f,
                            tx - 40, bcy, stroke, tx - 40, bcy + 4, esc(n)))
            warnings.append("connection %s crosses row boundary; rendered as "
                            "continuation connector #%s" % (cid, n))
        if c.get("label"):
            if pts is not None:
                lx = (pts[-2][0] + pts[-1][0]) / 2 if rb > ra else (pts[1][0] + pts[2][0]) / 2
                ly = (pts[-2][1] + pts[-1][1]) / 2 - 6 if rb > ra else (pts[1][1] + pts[2][1]) / 2 - 6
            else:
                lx, ly = ga["x"] + ga["w"] + 70, acy - 8
            parts.append('<g id="edge-label-%s" class="edge-label-layer">'
                         '<text class="edge-label" x="%.1f" y="%.1f" text-anchor="middle">%s</text></g>'
                         % (esc(cid), lx, ly, esc(c["label"])))
    parts.append('</g>')

    # nodes
    parts.append('<g id="layer-nodes">')
    for e in entities:
        kind = e.get("kind", "equipment")
        shape, fill, stroke = KIND_STYLE.get(kind, KIND_STYLE["equipment"])
        g = geo[e["id"]]
        cx, cy = g["x"] + g["w"] / 2, g["y"] + g["h"] / 2
        src = e.get("source") or {}
        parts.append('<g id="node-%s" data-kind="%s" data-source-file="%s" data-locator="%s">'
                     % (esc(e["id"]), esc(kind), esc(src.get("file", "")),
                        esc(src.get("locator", src.get("page", "")))))
        parts.append('<desc>%s</desc>' % esc(src.get("quote", "")))
        if shape == "rrect":
            parts.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="9" ry="9" '
                         'fill="%s" stroke="%s" stroke-width="1.8"/>' % (g["x"], g["y"], g["w"], g["h"], fill, stroke))
        elif shape == "pill":
            parts.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="%.1f" ry="%.1f" '
                         'fill="%s" stroke="%s" stroke-width="1.8"/>' % (g["x"], g["y"], g["w"], g["h"],
                                                                        g["h"] / 2.0, g["h"] / 2.0, fill, stroke))
        elif shape == "rect":
            parts.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" '
                         'fill="%s" stroke="%s" stroke-width="1.8"/>' % (g["x"], g["y"], g["w"], g["h"], fill, stroke))
        elif shape == "ellipse":
            parts.append('<ellipse cx="%.1f" cy="%.1f" rx="%.1f" ry="%.1f" '
                         'fill="%s" stroke="%s" stroke-width="1.8"/>' % (cx, cy, g["w"] / 2, g["h"] / 2, fill, stroke))
        elif shape == "circle":
            r = min(g["w"], g["h"]) / 2
            parts.append('<circle cx="%.1f" cy="%.1f" r="%.1f" '
                         'fill="%s" stroke="%s" stroke-width="1.8"/>' % (cx, cy, r, fill, stroke))
        elif shape == "diamond":
            pts = "%.1f,%.1f %.1f,%.1f %.1f,%.1f %.1f,%.1f" % (
                cx, g["y"], g["x"] + g["w"], cy, cx, g["y"] + g["h"], g["x"], cy)
            parts.append('<polygon points="%s" fill="%s" stroke="%s" stroke-width="1.8"/>' % (pts, fill, stroke))
        ty = g["y"] + 20
        for line in g["label_lines"]:
            parts.append('<text class="node-label" x="%.1f" y="%.1f" text-anchor="middle">%s</text>'
                         % (cx, ty + 4, esc(line)))
            ty += FONT_SIZE + 4
        for line in g["note_lines"]:
            parts.append('<text class="node-note" x="%.1f" y="%.1f" text-anchor="middle">%s</text>'
                         % (cx, ty + 2, esc(line)))
            ty += NOTE_SIZE + 3
        if e["id"] in step_by_entity:
            for no in step_by_entity[e["id"]]:
                parts.append('<g id="step-%s-%s"><circle class="step-badge" cx="%.1f" cy="%.1f" r="10"/>'
                             '<text class="step-no" x="%.1f" y="%.1f" text-anchor="middle">%s</text></g>'
                             % (esc(e["id"]), esc(no), g["x"] + 6, g["y"] + 6,
                                g["x"] + 6, g["y"] + 10, esc(no)))
        parts.append('</g>')
    parts.append('</g>')

    # legend (auto-generated from actually-used styles only)
    if legend_items:
        ly = y0 + body_h + 24
        parts.append('<g id="layer-legend">')
        parts.append('<rect x="%d" y="%.1f" width="300" height="%.1f" fill="#FFFFFF" stroke="#999999"/>'
                     % (MARGIN, ly - 16, legend_h - 22))
        parts.append('<text class="legend-text" x="%d" y="%.1f" font-weight="bold">图例 / Legend</text>'
                     % (MARGIN + 8, ly))
        ly += 18
        for f in used_flows:
            stroke, dash, ew = FLOW_STYLE.get(f, ("#333333", None, 2.0))
            dash_attr = ' stroke-dasharray="%s"' % dash if dash else ""
            parts.append('<g id="legend-flow-%s"><line x1="%d" y1="%.1f" x2="%d" y2="%.1f" '
                         'stroke="%s" stroke-width="%.1f"%s marker-end="url(#arrow-%s)"/>'
                         '<text class="legend-text" x="%d" y="%.1f">%s</text></g>'
                         % (esc(f), MARGIN + 8, ly - 4, MARGIN + 52, ly - 4,
                            stroke, ew, dash_attr, f, MARGIN + 62, ly, esc(FLOW_LABEL_ZH.get(f, f))))
            ly += 24
        for k in used_kinds:
            shape, fill, stroke = KIND_STYLE.get(k, KIND_STYLE["equipment"])
            if shape in ("ellipse", "circle"):
                parts.append('<g id="legend-kind-%s"><ellipse cx="%d" cy="%.1f" rx="16" ry="9" '
                             'fill="%s" stroke="%s" stroke-width="1.5"/>'
                             '<text class="legend-text" x="%d" y="%.1f">%s</text></g>'
                             % (esc(k), MARGIN + 24, ly - 4, fill, stroke, MARGIN + 62, ly,
                                esc(KIND_LABEL_ZH.get(k, k))))
            else:
                parts.append('<g id="legend-kind-%s"><rect x="%d" y="%.1f" width="32" height="14" rx="3" '
                             'fill="%s" stroke="%s" stroke-width="1.5"/>'
                             '<text class="legend-text" x="%d" y="%.1f">%s</text></g>'
                             % (esc(k), MARGIN + 8, ly - 12, fill, stroke, MARGIN + 62, ly,
                                esc(KIND_LABEL_ZH.get(k, k))))
            ly += 24
        parts.append('</g>')

    parts.append('</svg>')
    svg = '<?xml version="1.0" encoding="UTF-8"?>\n' + "\n".join(parts) + "\n"

    meta = {
        "ts": now_iso(),
        "title": title,
        "figure_type": spec.get("figure_type", "unknown"),
        "canvas": {"width": width, "height": height},
        "bands": len(bands),
        "font": font,
        "entities": {e["id"]: {"x": round(geo[e["id"]]["x"], 1), "y": round(geo[e["id"]]["y"], 1),
                               "w": round(geo[e["id"]]["w"], 1), "h": round(geo[e["id"]]["h"], 1),
                               "rank": ranks[e["id"]],
                               "label": e.get("label", e["id"])}
                     for e in entities},
        "edges": [{"id": c.get("id"), "from": c["from"], "to": c["to"],
                   "flow": c.get("flow", "material"),
                   "backward": ranks[c["to"]] <= ranks[c["from"]] and c["from"] != c["to"]}
                  for c in conns],
        "legend_items": legend_items,
        "warnings": warnings,
    }
    return svg, meta, warnings


def main(argv):
    spec_path = out_path = meta_path = None
    font = "Noto Sans CJK SC"
    for i, a in enumerate(argv):
        if a == "--spec" and i + 1 < len(argv):
            spec_path = argv[i + 1]
        elif a == "--out" and i + 1 < len(argv):
            out_path = argv[i + 1]
        elif a == "--meta" and i + 1 < len(argv):
            meta_path = argv[i + 1]
        elif a == "--font" and i + 1 < len(argv):
            font = argv[i + 1]
    if not (spec_path and out_path):
        eprint("usage: svg_render.py --spec figure_spec.json --out figure.svg "
               "[--meta layout.json] [--font NAME]")
        return 2
    spec = read_json(spec_path, default=None)
    if spec is None:
        eprint("[render] cannot read spec: %s" % spec_path)
        return 2
    svg, meta, warnings = render(spec, font=font)
    if svg is None:
        for w in warnings:
            eprint("[render][error] %s" % w)
        return 2
    write_text(out_path, svg)
    if meta_path:
        meta["spec_file"] = os.path.abspath(spec_path)
        meta["svg_file"] = os.path.abspath(out_path)
        write_json(meta_path, meta)
    for w in warnings:
        eprint("[render][warn] %s" % w)
    eprint("[render] nodes=%d edges=%d canvas=%sx%s -> %s"
           % (len(spec.get("entities") or []), len(spec.get("connections") or []),
              meta["canvas"]["width"], meta["canvas"]["height"], out_path))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
