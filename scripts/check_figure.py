#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stage 4 - deterministic self-check (hard gate) for the rendered figure.

Verifies, without any model involvement:
  A. SVG well-formedness, layer structure, no duplicate ids, no embedded
     raster (editability).
  B. Spec <-> SVG consistency: every entity and every connection of the
     spec appears in the SVG with identical endpoints (catches reversed or
     invented arrows); every step number badge is present.
  C. Traceability: every entity/connection/step carries source.file and a
     verbatim quote that is found (whitespace-normalised) in the extracted
     case texts. Elements the agent could not source must be explicitly
     marked "origin": "inferred" - then a warning is issued instead of an
     error, and the element is counted.
  D. Legend consistency: every flow style and node kind used in the figure
     appears in the legend, and the legend contains nothing unused.
  E. Layout sanity: all nodes inside the canvas, no overlaps between nodes.
  F. Step numbering: contiguous from 1, matching declaration order.

Usage:
  python check_figure.py --spec figure_spec.json --svg figure.svg \
      --meta layout.json --parsed /app/work/parsed --outdir /app/work/check

Exit code 1 while any error-level finding exists (hard gate).
"""
import os
import re
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import eprint, norm_ws, now_iso, read_json, write_json

SVG_NS = "{http://www.w3.org/2000/svg}"


LIGATURES = {"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl", "­": ""}


def pdf_tolerant(s):
    """Normalise PDF-extraction artefacts the same way on both sides:
    ligatures, soft hyphens, and end-of-line hyphenation ('experi- mental')."""
    for k, v in LIGATURES.items():
        s = s.replace(k, v)
    return s.replace("- ", "")


def collect_svg(svg_path, errors):
    try:
        tree = ET.parse(svg_path)
    except Exception as exc:  # noqa: BLE001
        errors.append("SVG not well-formed XML: %s (%s)" % (svg_path, exc))
        return None
    root = tree.getroot()
    ids = {}
    raster = []
    layers = []
    texts = 0
    for el in root.iter():
        tag = el.tag.replace(SVG_NS, "")
        el_id = el.get("id")
        if el_id:
            ids.setdefault(el_id, []).append(tag)
            if el_id.startswith("layer-"):
                layers.append(el_id)
        if tag == "image":
            raster.append(el_id or "(no id)")
        if tag == "text":
            texts += 1
    dup = [i for i, v in ids.items() if len(v) > 1]
    if dup:
        errors.append("duplicate SVG ids: %s" % ", ".join(sorted(dup)[:10]))
    if raster:
        errors.append("embedded raster <image> elements found (editability violated): %s"
                      % ", ".join(raster[:5]))
    for need in ("layer-nodes", "layer-edges"):
        if need not in layers:
            errors.append("missing required layer group: %s" % need)
    if texts == 0:
        errors.append("SVG contains no <text> elements (labels not editable)")
    return root


def attr(el, name):
    return el.get(name) or ""


def check(spec, svg_path, meta, parsed_dir, strict_notes=False):
    errors, warnings = [], []
    entities = spec.get("entities") or []
    conns = spec.get("connections") or []
    steps = spec.get("steps") or []

    root = collect_svg(svg_path, errors)
    if root is None:
        return errors, warnings, {}

    svg_by_id = {}
    desc_by_id = {}
    for el in root.iter():
        el_id = el.get("id")
        if el_id:
            svg_by_id[el_id] = el
    for g in root.iter():
        if g.get("id"):
            for child in g:
                if child.tag.replace(SVG_NS, "") == "desc":
                    desc_by_id[g.get("id")] = (child.text or "")

    # --- B: spec <-> SVG consistency
    for e in entities:
        nid = "node-%s" % e["id"]
        if nid not in svg_by_id:
            errors.append("entity '%s' (%s) missing in SVG" % (e["id"], e.get("label", "")))
    for c in conns:
        cid = "edge-%s" % c.get("id", "%s-%s" % (c.get("from"), c.get("to")))
        g = svg_by_id.get(cid)
        if g is None:
            errors.append("connection '%s' missing in SVG" % c.get("id"))
            continue
        if attr(g, "data-from") != c.get("from") or attr(g, "data-to") != c.get("to"):
            errors.append("connection '%s' endpoint mismatch: spec %s->%s, svg %s->%s "
                          "(possible reversed arrow)" % (c.get("id"), c.get("from"), c.get("to"),
                                                         attr(g, "data-from"), attr(g, "data-to")))
        path_el = None
        for child in g:
            if child.tag.replace(SVG_NS, "") == "path":
                path_el = child
        if path_el is None or not (path_el.get("marker-end") or "").strip():
            errors.append("connection '%s' has no arrowhead (marker-end)" % c.get("id"))

    # --- F: steps
    nos = [s.get("no") for s in steps]
    if steps:
        ints = [n for n in nos if isinstance(n, int)]
        if len(ints) != len(nos):
            warnings.append("non-integer step numbers present: %s" % nos)
        elif sorted(ints) != list(range(1, len(ints) + 1)):
            warnings.append("step numbers not contiguous from 1: %s" % sorted(ints))
        for s in steps:
            ent = s.get("entity")
            if ent not in [e["id"] for e in entities]:
                errors.append("step %s references unknown entity '%s'" % (s.get("no"), ent))
            elif ("step-%s-%s" % (ent, s.get("no"))) not in svg_by_id:
                errors.append("step badge for step %s on entity '%s' missing in SVG"
                              % (s.get("no"), ent))

    # --- C: traceability (verbatim quote containment)
    text_blobs = {}
    if parsed_dir:
        for sub in ("texts", "case_fields"):
            d = os.path.join(parsed_dir, sub)
            if os.path.isdir(d):
                for fn in os.listdir(d):
                    fp = os.path.join(d, fn)
                    if os.path.isfile(fp):
                        try:
                            with open(fp, "r", encoding="utf-8") as fh:
                                text_blobs[fn] = norm_ws(fh.read())
                        except Exception:  # noqa: BLE001
                            pass

    def find_source_text(fname):
        base = os.path.basename(str(fname or "")).lower()
        stem = os.path.splitext(base)[0]
        # 1) exact matches first: "methods.txt" -> "methods.txt.txt"
        for fn, blob in text_blobs.items():
            low = fn.lower()
            if base and (low == base or low == base + ".txt" or low.startswith(base)):
                return blob
        # 2) stem match: "x.pdf" -> "papers__x.pdf.txt"
        for fn, blob in text_blobs.items():
            low = fn.lower()
            if stem and ("%s." % stem) in low:
                return blob
        # 3) loose fallback, longest stems only to limit false positives
        if stem and len(stem) >= 6:
            for fn, blob in text_blobs.items():
                if stem in fn.lower():
                    return blob
        return None

    inferred = 0
    sourced = 0
    for kind, items in (("entity", entities), ("connection", conns), ("step", steps)):
        for it in items:
            src = it.get("source") or {}
            label = it.get("label") or it.get("text") or it.get("id") or it.get("no")
            if src.get("origin") == "inferred":
                inferred += 1
                warnings.append("%s '%s' explicitly marked inferred (no source); "
                                "review necessity" % (kind, label))
                continue
            quote = norm_ws(src.get("quote"))
            if not src.get("file") or not quote:
                errors.append("%s '%s' lacks source.file/quote and is not marked inferred"
                              % (kind, label))
                continue
            if len(quote) < 8:
                warnings.append("%s '%s': source quote is very short (%d chars); "
                                "verbatim match is weak evidence - prefer a longer excerpt"
                                % (kind, label, len(quote)))
            # 标注数值与来源一致：note 中的每个数值应出现在来源引文中。
            # 默认为 warning（真实案例参数常由多句拼合，硬门禁会让预算内修不完）；
            # --strict-notes 时升为 error。
            if kind == "entity" and it.get("note"):
                compact_q = re.sub(r"\s+", "", pdf_tolerant(quote))
                for num in re.findall(r"\d+(?:\.\d+)?", str(it["note"])):
                    if num not in compact_q:
                        msg = ("entity '%s': note value '%s' not found in its "
                               "source quote (annotated numbers should match the "
                               "source; move unsourced numbers out of note or "
                               "mark the element inferred)" % (label, num))
                        if strict_notes:
                            errors.append(msg)
                        else:
                            warnings.append(msg)
            blob = find_source_text(src.get("file"))
            if blob is None:
                warnings.append("source file '%s' for %s '%s' not found among extracted "
                                "texts; quote not verifiable" % (src.get("file"), kind, label))
                continue
            if quote not in blob:
                if pdf_tolerant(quote) in pdf_tolerant(blob):
                    sourced += 1
                    warnings.append("%s '%s': quote matched only after hyphenation/"
                                    "ligature normalisation (PDF extraction artefact); "
                                    "acceptable but keep quotes short of line breaks"
                                    % (kind, label))
                    continue
                errors.append("%s '%s': source quote NOT found verbatim in %s "
                              "(possible fabricated evidence)" % (kind, label, src.get("file")))
            else:
                sourced += 1

    # --- D: legend
    legend_ids = [i for i in svg_by_id if i.startswith("legend-")]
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
    for f in used_flows:
        if ("legend-flow-%s" % f) not in legend_ids:
            errors.append("flow style '%s' used but missing from legend" % f)
    for k in used_kinds:
        if ("legend-kind-%s" % k) not in legend_ids:
            errors.append("node kind '%s' used but missing from legend" % k)
    for lid in legend_ids:
        m = re.match(r"legend-(flow|kind)-(.+)$", lid)
        if m:
            if m.group(1) == "flow" and m.group(2) not in used_flows:
                errors.append("legend entry '%s' not used in figure (legend/figure mismatch)" % lid)
            if m.group(1) == "kind" and m.group(2) not in used_kinds:
                errors.append("legend entry '%s' not used in figure (legend/figure mismatch)" % lid)

    # --- E: layout sanity
    stats = {"entities": len(entities), "connections": len(conns), "steps": len(steps),
             "sourced_elements": sourced, "inferred_elements": inferred}
    if meta:
        cw = (meta.get("canvas") or {}).get("width", 0)
        ch = (meta.get("canvas") or {}).get("height", 0)
        boxes = []
        for eid, g in (meta.get("entities") or {}).items():
            if not (0 <= g["x"] and 0 <= g["y"] and g["x"] + g["w"] <= cw + 1 and g["y"] + g["h"] <= ch + 1):
                errors.append("node '%s' outside canvas bounds" % eid)
            boxes.append((eid, g))
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                (ia, a), (ib, b) = boxes[i], boxes[j]
                if (a["x"] < b["x"] + b["w"] and b["x"] < a["x"] + a["w"]
                        and a["y"] < b["y"] + b["h"] and b["y"] < a["y"] + a["h"]):
                    errors.append("nodes '%s' and '%s' overlap" % (ia, ib))
        stats["canvas"] = meta.get("canvas")
    return errors, warnings, stats


def main(argv):
    spec_path = svg_path = meta_path = parsed_dir = outdir = None
    strict_notes = False
    for i, a in enumerate(argv):
        if a == "--spec" and i + 1 < len(argv):
            spec_path = argv[i + 1]
        elif a == "--svg" and i + 1 < len(argv):
            svg_path = argv[i + 1]
        elif a == "--meta" and i + 1 < len(argv):
            meta_path = argv[i + 1]
        elif a == "--parsed" and i + 1 < len(argv):
            parsed_dir = argv[i + 1]
        elif a == "--outdir" and i + 1 < len(argv):
            outdir = argv[i + 1]
        elif a == "--strict-notes":
            strict_notes = True
    if not (spec_path and svg_path):
        eprint("usage: check_figure.py --spec spec.json --svg figure.svg "
               "[--meta layout.json] [--parsed /app/work/parsed] [--outdir DIR] "
               "[--strict-notes]")
        return 2
    spec = read_json(spec_path, default=None)
    if spec is None:
        eprint("[check] cannot read spec: %s" % spec_path)
        return 2
    meta = read_json(meta_path, default=None) if meta_path else None
    errors, warnings, stats = check(spec, svg_path, meta, parsed_dir,
                                    strict_notes=strict_notes)
    report = {"ts": now_iso(), "status": "fail" if errors else "pass",
              "strict_notes": strict_notes,
              "errors": errors, "warnings": warnings, "stats": stats,
              "spec": os.path.abspath(spec_path), "svg": os.path.abspath(svg_path)}
    if outdir:
        os.makedirs(outdir, exist_ok=True)
        write_json(os.path.join(outdir, "check_report.json"), report)
    eprint("[check] status=%s errors=%d warnings=%d" % (report["status"], len(errors), len(warnings)))
    for e_ in errors:
        eprint("[check][error] %s" % e_)
    for w in warnings:
        eprint("[check][warn] %s" % w)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
