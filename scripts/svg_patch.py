#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Edit mode - apply a declared patch list to an existing editable SVG
(source-preserving edit), as required when a case asks to *modify* a
provided figure rather than draw a new one.

Preservation guarantee: the input SVG is parsed and re-serialised only
through ElementTree with the original tree; every element the patch does
not touch is left structurally identical (same ids, same geometry). The
script reports per-op status and a before/after element census so a
reviewer can confirm nothing unrelated changed.

Patch file (JSON):
{
  "edits": [
    {"op": "set-text",   "id": "node-E1-label", "value": "新名称",
     "reason": "rename per task", "source": {"file": "...", "quote": "..."}},
    {"op": "set-attr",   "id": "edge-C1", "attr": "stroke", "value": "#C0392B"},
    {"op": "remove",     "id": "legend-kind-waste"},
    {"op": "comment",    "id": "node-E3", "note": "flagged for human review"}
  ]
}

Ops: set-text (replace text of the <text> with this id, or of the first
<text> child of the group with this id), set-attr, remove, comment (adds a
<desc> note). Unknown ids are errors, unknown ops are errors; the output
SVG is only written when every op applied cleanly unless --partial.

Usage:
  python svg_patch.py --in source.svg --patch patch.json --out edited.svg \
      --report patch_report.json
"""
import os
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import eprint, now_iso, read_json, write_json, write_text

SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)


def census(root):
    count = 0
    ids = set()
    texts = 0
    for el in root.iter():
        count += 1
        if el.get("id"):
            ids.add(el.get("id"))
        if el.tag.replace("{%s}" % SVG_NS, "") == "text":
            texts += 1
    return {"elements": count, "ids": len(ids), "texts": texts}


def find_by_id(root, target):
    for el in root.iter():
        if el.get("id") == target:
            return el
    return None


def first_text(el):
    if el.tag.replace("{%s}" % SVG_NS, "") == "text":
        return el
    for child in el.iter():
        if child.tag.replace("{%s}" % SVG_NS, "") == "text":
            return child
    return None


def parent_of(root, target):
    for el in root.iter():
        for child in el:
            if child is target:
                return el
    return None


def apply_patch(svg_in, patch, allow_partial=False):
    tree = ET.parse(svg_in)
    root = tree.getroot()
    before = census(root)
    results = []
    errors = []
    for i, op in enumerate(patch.get("edits") or []):
        kind = op.get("op")
        tid = op.get("id")
        status = "applied"
        detail = ""
        el = find_by_id(root, tid) if tid else None
        if el is None:
            status = "error"
            detail = "id not found: %s" % tid
        elif kind == "set-text":
            t = first_text(el)
            if t is None:
                status, detail = "error", "no <text> under id %s" % tid
            else:
                old = t.text
                t.text = str(op.get("value", ""))
                detail = "text '%s' -> '%s'" % (old, t.text)
        elif kind == "set-attr":
            el.set(op.get("attr"), str(op.get("value", "")))
            detail = "%s=%s" % (op.get("attr"), op.get("value"))
        elif kind == "remove":
            par = parent_of(root, el)
            if par is None:
                status, detail = "error", "cannot remove root"
            else:
                par.remove(el)
        elif kind == "comment":
            desc = ET.SubElement(el, "{%s}desc" % SVG_NS)
            desc.text = str(op.get("note", ""))
        else:
            status, detail = "error", "unknown op: %s" % kind
        if status == "error":
            errors.append("edit %d (%s on %s): %s" % (i, kind, tid, detail))
        results.append({"index": i, "op": kind, "id": tid, "status": status,
                        "detail": detail, "reason": op.get("reason"),
                        "source": op.get("source")})
    if errors and not allow_partial:
        return None, {"status": "rejected", "errors": errors, "ops": results,
                      "census_before": before}
    after = census(root)
    removed_ids = before and None
    report = {
        "ts": now_iso(),
        "status": "applied" if not errors else "partial",
        "errors": errors,
        "ops": results,
        "census_before": before,
        "census_after": after,
        "elements_delta": after["elements"] - before["elements"],
        "texts_delta": after["texts"] - before["texts"],
        "untouched_note": "all elements not named by an edit op keep their "
                          "original id, attributes and geometry",
    }
    out = ET.tostring(root, encoding="unicode", xml_declaration=True)
    return out, report


def inspect_svg(svg_in):
    """Print an inventory of id-addressable elements so the agent can write
    patch ops without guessing ids."""
    root = ET.parse(svg_in).getroot()
    rows = []
    for el in root.iter():
        el_id = el.get("id")
        if not el_id:
            continue
        tag = el.tag.replace("{%s}" % SVG_NS, "")
        txt = ""
        if tag == "text":
            txt = "".join(el.itertext()).strip()
        else:
            for child in el.iter():
                if child.tag.replace("{%s}" % SVG_NS, "") == "text":
                    txt = "".join(child.itertext()).strip()
                    break
        rows.append({"id": el_id, "tag": tag, "text": txt[:60],
                     "class": el.get("class", "")})
    for r in rows:
        eprint("%-28s %-8s %-14s %s" % (r["id"], r["tag"], r["class"], r["text"]))
    eprint("[inspect] %d id-addressable elements" % len(rows))
    return 0


def main(argv):
    svg_in = patch_path = svg_out = report_path = None
    allow_partial = False
    inspect_only = False
    for i, a in enumerate(argv):
        if a == "--in" and i + 1 < len(argv):
            svg_in = argv[i + 1]
        elif a == "--patch" and i + 1 < len(argv):
            patch_path = argv[i + 1]
        elif a == "--out" and i + 1 < len(argv):
            svg_out = argv[i + 1]
        elif a == "--report" and i + 1 < len(argv):
            report_path = argv[i + 1]
        elif a == "--partial":
            allow_partial = True
        elif a == "--inspect":
            inspect_only = True
    if inspect_only:
        if not svg_in:
            eprint("usage: svg_patch.py --inspect --in source.svg")
            return 2
        return inspect_svg(svg_in)
    if not (svg_in and patch_path and svg_out):
        eprint("usage: svg_patch.py --in source.svg --patch patch.json "
               "--out edited.svg [--report report.json] [--partial]")
        return 2
    patch = read_json(patch_path, default=None)
    if patch is None:
        eprint("[patch] cannot read patch file: %s" % patch_path)
        return 2
    try:
        out, report = apply_patch(svg_in, patch, allow_partial=allow_partial)
    except Exception as exc:  # noqa: BLE001
        eprint("[patch] failed: %s" % exc)
        return 2
    if report_path:
        write_json(report_path, report)
    if out is None:
        eprint("[patch] rejected: %d errors" % len(report.get("errors", [])))
        return 1
    write_text(svg_out, out)
    eprint("[patch] status=%s ops=%d elements_delta=%s -> %s"
           % (report["status"], len(report.get("ops", [])),
              report.get("elements_delta"), svg_out))
    return 0 if report["status"] == "applied" else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
