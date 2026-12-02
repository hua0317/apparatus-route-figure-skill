#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Last-resort export backend: redraw the skill's own SVG with matplotlib
and write PNG (>=300 dpi) and vector PDF.

Why this exists: evaluation images ship "scientific-python" (matplotlib
almost always present) but are not guaranteed to have rsvg-convert,
inkscape or cairosvg. Without any of them the SVG-only delivery loses the
required PNG/PDF previews. This module parses the deterministic SVG
produced by svg_render.py (its structure is fully known) and redraws it,
so PNG/PDF export degrades gracefully instead of failing.

Only the element vocabulary of svg_render.py is supported: rect, ellipse,
circle, polygon, straight-segment path (M/L) with marker-end, and text
with the skill's CSS classes. Anything else is skipped with a warning.

Usage:
  python mpl_export.py --svg figure.svg --outdir DIR [--basename figure]
      [--dpi 300] [--font "Noto Sans CJK SC"] [--report report.json]
Exit 0 when both PNG and PDF were written and verified, 1 otherwise.
"""
import os
import re
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import eprint, now_iso, write_json

SVG_NS = "{http://www.w3.org/2000/svg}"
CLASS_SIZE = {"node-label": 14, "node-note": 11, "phase-label": 13,
              "edge-label": 11, "title": 18, "legend-text": 11, "step-no": 11}
CLASS_FILL = {"node-note": "#444444", "edge-label": "#333333",
              "step-no": "#FFFFFF"}
CLASS_SHAPE_FILL = {"step-badge": "#333333"}  # fills defined via CSS class in the SVG
CJK_PREF = ["Noto Sans CJK SC", "Source Han Sans SC", "Noto Sans SC",
            "Microsoft YaHei", "SimHei", "WenQuanYi Zen Hei", "SimSun"]


def pick_font(preferred):
    from matplotlib import font_manager as fm
    available = {f.name for f in fm.fontManager.ttflist}
    for name in [preferred] + CJK_PREF:
        if name and name in available:
            return name, None
    return preferred or "sans-serif", (
        "no CJK font from the preference list found in matplotlib; "
        "glyphs may render as boxes - install/register a CJK font")


def dash_to_ls(dash):
    if not dash:
        return "solid"
    try:
        parts = [float(x) for x in dash.split(",")]
        return (0, (parts[0], parts[1]))
    except Exception:  # noqa: BLE001
        return "dashed"


def export(svg_path, outdir, basename="figure", dpi=300, font=None, report_path=None):
    warnings = []
    rep = {"ts": now_iso(), "backend": "matplotlib-svg-redraw",
           "svg": os.path.abspath(svg_path), "dpi": dpi, "targets": {}}
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.patches import (Circle, Ellipse, FancyBboxPatch,
                                        Polygon, Rectangle)
        from matplotlib.lines import Line2D
    except ImportError as exc:
        rep["status"] = "failed"
        rep["warnings"] = ["matplotlib unavailable: %s" % exc]
        if report_path:
            write_json(report_path, rep)
        return rep

    family, fw = pick_font(font)
    if fw:
        warnings.append(fw)
    try:
        plt.rcParams["text.parse_math"] = False
    except Exception:  # noqa: BLE001
        pass
    plt.rcParams["font.family"] = family
    plt.rcParams["axes.unicode_minus"] = False

    root = ET.parse(svg_path).getroot()
    vw = float(root.get("width", 800))
    vh = float(root.get("height", 600))
    skipped = {}

    fig = plt.figure(figsize=(vw / 96.0, vh / 96.0), dpi=dpi)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, vw)
    ax.set_ylim(0, vh)
    ax.invert_yaxis()
    ax.axis("off")

    def add_shape(el, tag):
        fill = el.get("fill") or CLASS_SHAPE_FILL.get(el.get("class", ""), "none")
        stroke = el.get("stroke", "none")
        lw = float(el.get("stroke-width", 1.5))
        if tag == "rect":
            x, y = float(el.get("x")), float(el.get("y"))
            w, h = float(el.get("width")), float(el.get("height"))
            if el.get("rx") and float(el.get("rx")) > 0:
                p = FancyBboxPatch((x, y), w, h,
                                   boxstyle="round,pad=0,rounding_size=%s" % el.get("rx"),
                                   linewidth=lw, edgecolor=stroke, facecolor=fill,
                                   mutation_aspect=1)
            else:
                p = Rectangle((x, y), w, h, linewidth=lw,
                              edgecolor=stroke, facecolor=fill)
            ax.add_patch(p)
        elif tag == "ellipse":
            ax.add_patch(Ellipse((float(el.get("cx")), float(el.get("cy"))),
                                 2 * float(el.get("rx")), 2 * float(el.get("ry")),
                                 linewidth=lw, edgecolor=stroke, facecolor=fill))
        elif tag == "circle":
            ax.add_patch(Circle((float(el.get("cx")), float(el.get("cy"))),
                                float(el.get("r")), linewidth=lw,
                                edgecolor=stroke, facecolor=fill))
        elif tag == "polygon":
            pts = [tuple(map(float, p.split(",")))
                   for p in el.get("points", "").split()]
            ax.add_patch(Polygon(pts, closed=True, linewidth=lw,
                                 edgecolor=stroke, facecolor=fill))

    def walk(node):
        for child in node:
            if child.tag.replace(SVG_NS, "") == "defs":
                continue  # marker definitions are not figure content
            yield child
            yield from walk(child)

    for el in walk(root):
        tag = el.tag.replace(SVG_NS, "")
        if tag in ("rect", "ellipse", "circle", "polygon"):
            add_shape(el, tag)
        elif tag == "line":
            ls = dash_to_ls(el.get("stroke-dasharray"))
            ax.add_line(Line2D([float(el.get("x1")), float(el.get("x2"))],
                               [float(el.get("y1")), float(el.get("y2"))],
                               color=el.get("stroke", "#333"),
                               linewidth=float(el.get("stroke-width", 1.5)),
                               linestyle=ls))
            if el.get("marker-end"):
                ax.annotate("", xy=(float(el.get("x2")), float(el.get("y2"))),
                            xytext=(float(el.get("x1")), float(el.get("y1"))),
                            arrowprops=dict(arrowstyle="-|>", color=el.get("stroke", "#333"),
                                            lw=0, mutation_scale=16))
        elif tag == "path":
            d = el.get("d", "")
            pts = [(float(a), float(b)) for a, b in
                   re.findall(r"([\d.\-]+),([\d.\-]+)", d)]
            if len(pts) >= 2:
                stroke = el.get("stroke", "#333")
                ls = dash_to_ls(el.get("stroke-dasharray"))
                xs, ys = zip(*pts)
                ax.add_line(Line2D(xs, ys, color=stroke,
                                   linewidth=float(el.get("stroke-width", 2.0)),
                                   linestyle=ls))
                if el.get("marker-end"):
                    ax.annotate("", xy=pts[-1], xytext=pts[-2],
                                arrowprops=dict(arrowstyle="-|>", color=stroke,
                                                lw=0, mutation_scale=16))
        elif tag == "text":
            cls = el.get("class", "")
            size = CLASS_SIZE.get(cls, 11)
            color = CLASS_FILL.get(cls, "#111111")
            weight = "bold" if cls in ("title", "phase-label", "step-no") else "normal"
            ha = "center" if el.get("text-anchor") == "middle" else "left"
            txt = "".join(el.itertext())
            if txt.strip():
                ax.text(float(el.get("x", 0)), float(el.get("y", 0)), txt,
                        fontsize=size * 72.0 / 96.0, color=color, ha=ha, va="baseline",
                        fontweight=weight)
        elif tag in ("svg", "g", "defs", "marker", "style", "desc", "title"):
            continue
        else:
            skipped[tag] = skipped.get(tag, 0) + 1
    if skipped:
        warnings.append("SVG elements skipped by matplotlib redraw: %s" % skipped)

    os.makedirs(outdir, exist_ok=True)
    png_path = os.path.join(outdir, basename + ".png")
    pdf_path = os.path.join(outdir, basename + ".pdf")
    fig.savefig(png_path, dpi=dpi)
    try:
        from matplotlib import rcParams
        rcParams["pdf.fonttype"] = 42  # embed TrueType so CJK survives
    except Exception:  # noqa: BLE001
        pass
    fig.savefig(pdf_path)
    plt.close(fig)

    for name, path in (("png", png_path), ("pdf", pdf_path)):
        t = {"path": path, "exists": os.path.isfile(path)}
        if t["exists"]:
            t["bytes"] = os.path.getsize(path)
        rep["targets"][name] = t
    rep["font_used"] = family
    rep["warnings"] = warnings
    rep["status"] = "ok" if all(t.get("exists") and t.get("bytes", 0) > 800
                                for t in rep["targets"].values()) else "failed"
    if report_path:
        write_json(report_path, rep)
    return rep


def main(argv):
    svg_path = outdir = report_path = None
    basename, dpi, font = "figure", 300, None
    for i, a in enumerate(argv):
        if a == "--svg" and i + 1 < len(argv):
            svg_path = argv[i + 1]
        elif a == "--outdir" and i + 1 < len(argv):
            outdir = argv[i + 1]
        elif a == "--basename" and i + 1 < len(argv):
            basename = argv[i + 1]
        elif a == "--dpi" and i + 1 < len(argv):
            dpi = int(argv[i + 1])
        elif a == "--font" and i + 1 < len(argv):
            font = argv[i + 1]
        elif a == "--report" and i + 1 < len(argv):
            report_path = argv[i + 1]
    if not (svg_path and outdir):
        eprint("usage: mpl_export.py --svg figure.svg --outdir DIR "
               "[--basename figure] [--dpi 300] [--font NAME] [--report R]")
        return 2
    rep = export(svg_path, outdir, basename, dpi, font, report_path)
    eprint("[mpl_export] status=%s font=%s png=%s pdf=%s"
           % (rep["status"], rep.get("font_used"),
              rep["targets"].get("png", {}).get("exists"),
              rep["targets"].get("pdf", {}).get("exists")))
    for w in rep.get("warnings", []):
        eprint("[mpl_export][warn] %s" % w)
    return 0 if rep["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
