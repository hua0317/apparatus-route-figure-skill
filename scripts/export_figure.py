#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stage 5 - export the editable SVG to PNG (>=300 dpi) and PDF, with
backend probing and honest verification.

Backend order (first available wins, recorded in the report):
  PNG/PDF: rsvg-convert -> inkscape -> cairosvg (python module)
  PNG from PDF fallback: pdftoppm / pdftocairo (poppler)
Font handling: the agent passes --font with a family confirmed to exist
(font-discovery tool / fc-list). The report records the font stack and
warns if no CJK-capable family could be confirmed - never claims fonts
are embedded when they were not checked.

Verification performed after export:
  * files exist and are non-trivial in size;
  * PNG pixel dimensions meet the requested dpi for the canvas size;
  * PDF header is %PDF and page count >= 1 (via pypdf when available,
    else raw /Type /Page count).

Usage:
  python export_figure.py --svg /app/output/figure.svg \
      --outdir /app/output --basename figure --dpi 300 \
      --font "Noto Sans CJK SC" --report /app/work/export_report.json

Exit code 0 when at least one usable export was produced; 1 when every
target failed (the caller must then record the failure honestly).
"""
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import eprint, now_iso, read_json, write_json, which_any

PX_PER_INCH_AT_UNIT_96 = 96.0  # SVG user units are px at 96dpi


def run(cmd, timeout=180):
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=timeout)
        return p.returncode, p.stderr.decode("utf-8", errors="replace")[:400]
    except Exception as exc:  # noqa: BLE001
        return -1, str(exc)


def svg_size(svg_path):
    txt = open(svg_path, "r", encoding="utf-8").read(2000)
    m = re.search(r'viewBox="[\d.\-]+\s+[\d.\-]+\s+([\d.]+)\s+([\d.]+)"', txt)
    if m:
        return float(m.group(1)), float(m.group(2))
    w = re.search(r'width="(\d+)', txt)
    h = re.search(r'height="(\d+)', txt)
    if w and h:
        return float(w.group(1)), float(h.group(1))
    return None, None


def export(svg_path, outdir, basename, dpi, font=None):
    report = {"ts": now_iso(), "svg": os.path.abspath(svg_path), "dpi": dpi,
              "targets": {}, "backend": None, "warnings": []}
    os.makedirs(outdir, exist_ok=True)
    png_path = os.path.join(outdir, basename + ".png")
    pdf_path = os.path.join(outdir, basename + ".pdf")

    cairosvg = None
    try:
        import cairosvg  # noqa: F401
        cairosvg = True
    except ImportError:
        cairosvg = None

    rsvg = which_any(["rsvg-convert"])
    inkscape = which_any(["inkscape"])

    if rsvg:
        report["backend"] = "rsvg-convert"
        rc1, err1 = run([rsvg, "-d", str(dpi), "-p", str(dpi), "-f", "png", "-o", png_path, svg_path])
        rc2, err2 = run([rsvg, "-f", "pdf", "-o", pdf_path, svg_path])
        if rc1:
            report["warnings"].append("rsvg png failed: %s" % err1)
        if rc2:
            report["warnings"].append("rsvg pdf failed: %s" % err2)
    elif inkscape:
        report["backend"] = "inkscape"
        rc1, err1 = run([inkscape, svg_path, "--export-type=png",
                         "--export-filename=%s" % png_path, "--export-dpi=%d" % dpi])
        rc2, err2 = run([inkscape, svg_path, "--export-type=pdf",
                         "--export-filename=%s" % pdf_path])
        if rc1:
            report["warnings"].append("inkscape png failed: %s" % err1)
        if rc2:
            report["warnings"].append("inkscape pdf failed: %s" % err2)
    elif cairosvg:
        report["backend"] = "cairosvg"
        try:
            import cairosvg as cs
            cs.svg2png(url=svg_path, write_to=png_path, dpi=dpi,
                       scale=dpi / PX_PER_INCH_AT_UNIT_96)
        except Exception as exc:  # noqa: BLE001
            report["warnings"].append("cairosvg png failed: %s" % exc)
        try:
            import cairosvg as cs
            cs.svg2pdf(url=svg_path, write_to=pdf_path)
        except Exception as exc:  # noqa: BLE001
            report["warnings"].append("cairosvg pdf failed: %s" % exc)
    else:
        report["warnings"].append("no SVG rasteriser found (rsvg-convert/inkscape/cairosvg)")

    # final fallback: matplotlib redraw of the skill's own SVG
    if not (os.path.isfile(png_path) and os.path.isfile(pdf_path)):
        try:
            import mpl_export
            sub = mpl_export.export(svg_path, outdir, basename, dpi, font=font)
            if sub.get("status") == "ok":
                report["backend"] = report["backend"] or "matplotlib-svg-redraw"
                if report["backend"] != "matplotlib-svg-redraw":
                    report["warnings"].append(
                        "primary backend incomplete; filled by matplotlib redraw")
                report["warnings"].extend(sub.get("warnings", []))
        except Exception as exc:  # noqa: BLE001
            report["warnings"].append("matplotlib fallback failed: %s" % exc)

    # fallback: PNG from PDF via poppler
    if not os.path.isfile(png_path) and os.path.isfile(pdf_path):
        pdftoppm = which_any(["pdftoppm", "pdftocairo"])
        if pdftoppm:
            prefix = os.path.join(outdir, basename)
            rc, err = run([pdftoppm, "-png", "-r", str(dpi), pdf_path, prefix])
            gen = prefix + "-1.png"
            if rc == 0 and os.path.isfile(gen):
                os.replace(gen, png_path)
                report["warnings"].append("PNG produced from PDF via %s" % os.path.basename(pdftoppm))
            elif rc:
                report["warnings"].append("pdftoppm failed: %s" % err)

    # verification
    vw, vh = svg_size(svg_path)
    for name, path in (("png", png_path), ("pdf", pdf_path)):
        t = {"path": path, "exists": os.path.isfile(path)}
        if t["exists"]:
            t["bytes"] = os.path.getsize(path)
            if t["bytes"] < 800:
                t["suspicious"] = "file too small (%d bytes)" % t["bytes"]
        if name == "png" and t["exists"] and vw:
            try:
                with open(path, "rb") as fh:
                    head = fh.read(26)
                pw = int.from_bytes(head[16:20], "big")
                ph = int.from_bytes(head[20:24], "big")
                t["pixels"] = [pw, ph]
                need_w = vw / PX_PER_INCH_AT_UNIT_96 * dpi
                if pw < need_w * 0.9:
                    t["dpi_shortfall"] = "expected >= %d px wide at %d dpi, got %d" % (need_w, dpi, pw)
            except Exception as exc:  # noqa: BLE001
                t["verify_error"] = str(exc)
        if name == "pdf" and t["exists"]:
            try:
                with open(path, "rb") as fh:
                    raw = fh.read()
                t["header_ok"] = raw[:5] == b"%PDF-"
                pages = None
                try:
                    from pypdf import PdfReader
                    pages = len(PdfReader(path).pages)
                except Exception:  # noqa: BLE001
                    n = len(re.findall(rb"/Type\s*/Page[^s/]", raw))
                    pages = n if n else None
                t["pages"] = pages
                if pages is None:
                    t["pages_note"] = "page count not determinable (compressed page tree)"
                if not t["header_ok"]:
                    t["suspicious"] = "missing %PDF header"
            except Exception as exc:  # noqa: BLE001
                t["verify_error"] = str(exc)
        report["targets"][name] = t
    ok = any(t.get("exists") and not t.get("suspicious") for t in report["targets"].values())
    report["status"] = "ok" if ok else "failed"
    return report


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
        eprint("usage: export_figure.py --svg figure.svg --outdir DIR "
               "[--basename figure] [--dpi 300] [--font NAME] [--report report.json]")
        return 2
    rep = export(svg_path, outdir, basename, dpi, font=font)
    rep["font_declared"] = font
    if font:
        rep["font_note"] = ("font family declared in SVG style: %s; embedding is the "
                            "rasteriser's responsibility (%s)" % (font, rep["backend"]))
    else:
        rep.setdefault("warnings", []).append(
            "no --font passed; CJK glyphs depend on the rasteriser default font")
    if report_path:
        write_json(report_path, rep)
    eprint("[export] backend=%s status=%s png=%s pdf=%s"
           % (rep["backend"], rep["status"],
              rep["targets"].get("png", {}).get("exists"),
              rep["targets"].get("pdf", {}).get("exists")))
    for w in rep.get("warnings", []):
        eprint("[export][warn] %s" % w)
    return 0 if rep["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
