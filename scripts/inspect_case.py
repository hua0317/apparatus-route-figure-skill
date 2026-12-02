#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stage 1 - inspect the case: inventory inputs, extract readable text,
and write an honest stub result.json as early as possible.

Outputs (under --outdir, default /app/work/parsed):
  summary.json      case_id, output_contract fields, file inventory, warnings
  materials.json    per-file role guess, size, extracted-text location
  texts/<name>.txt  extracted plain text for every readable material
                    (PDF via pdftotext -> PyMuPDF -> pypdf; md/txt/csv/json
                    read directly; SVG read directly for edit tasks)
  case_fields/      long text fields embedded in case.json, dumped to files

Also writes a stub <output>/result.json (status=partial, all contract
fields null) so a compliant deliverable exists even if the run is cut
short. build_result.py overwrites it at the end.

Usage:
  python inspect_case.py --case /input/case.json --input /input \
      --outdir /app/work/parsed --output /app/output \
      --answers /app/work/answers.json
"""
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import eprint, now_iso, read_json, read_text, write_json, write_text, which_any

TEXT_EXT = {".md", ".txt", ".csv", ".tsv", ".json", ".yaml", ".yml", ".tex", ".xml", ".svg", ".htm", ".html"}
SKIP_DIRS = {"node_modules", ".git", "__pycache__"}


def extract_pdf(path, warnings):
    """Try pdftotext, then PyMuPDF, then pypdf. Return text or None."""
    pdftotext = which_any(["pdftotext"])
    if pdftotext:
        try:
            out = subprocess.run(
                [pdftotext, "-layout", path, "-"],
                capture_output=True, timeout=120)
            if out.returncode == 0 and out.stdout:
                raw = out.stdout.decode("utf-8", errors="replace")
                # pdftotext separates pages with form feeds; turn them into
                # explicit page markers so evidence can cite page numbers
                pages = raw.split("\f")
                return "\n".join("<!-- p%d -->\n%s" % (i + 1, p)
                                 for i, p in enumerate(pages) if p.strip())
            warnings.append("pdftotext failed for %s: %s" % (os.path.basename(path), out.stderr.decode("utf-8", errors="replace")[:200]))
        except Exception as exc:  # noqa: BLE001
            warnings.append("pdftotext error for %s: %s" % (os.path.basename(path), exc))
    try:
        import fitz  # PyMuPDF
        doc = fitz.open(path)
        parts = []
        for i, page in enumerate(doc):
            parts.append("<!-- p%d -->\n%s" % (i + 1, page.get_text()))
        doc.close()
        return "\n".join(parts)
    except ImportError:
        pass
    except Exception as exc:  # noqa: BLE001
        warnings.append("PyMuPDF error for %s: %s" % (os.path.basename(path), exc))
    try:
        from pypdf import PdfReader
        reader = PdfReader(path)
        return "\n".join("<!-- p%d -->\n%s" % (i + 1, (p.extract_text() or ""))
                         for i, p in enumerate(reader.pages))
    except ImportError:
        warnings.append("no PDF backend available for %s (install poppler-utils or pymupdf)" % os.path.basename(path))
    except Exception as exc:  # noqa: BLE001
        warnings.append("pypdf error for %s: %s" % (os.path.basename(path), exc))
    return None


def guess_role(name, text_sample):
    n = name.lower()
    if n.endswith(".pdf"):
        return "paper_or_manual_pdf"
    if n.endswith(".svg"):
        return "editable_svg_source"
    if n.endswith((".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp")):
        return "reference_bitmap"
    if n.endswith((".csv", ".tsv")):
        return "data_table"
    if "task" in n or "readme" in n:
        return "task_description"
    if text_sample and any(k in text_sample for k in ("装置", "apparatus", "setup", "工艺流程", "技术路线")):
        return "method_or_protocol_text"
    return "material_text"


def contract_fields(case):
    oc = case.get("output_contract") or case.get("output-contract") or {}
    if isinstance(oc, dict):
        return list(oc.keys())
    if isinstance(oc, list):
        fields = []
        for item in oc:
            if isinstance(item, str):
                fields.append(item)
            elif isinstance(item, dict):
                fields.append(item.get("name") or item.get("field") or item.get("key") or str(item))
        return [f for f in fields if f]
    if isinstance(oc, str):
        return [oc]
    return []


def write_stub_result(output_dir, case, warnings):
    fields = contract_fields(case)
    stub = {
        "case_id": case.get("case_id") or case.get("id") or case.get("caseId") or "unknown_case",
        "status": "partial",
        "result": {f: None for f in fields},
        "evidence": [],
        "sources": [],
        "uncertainties": ["stub written by inspect_case.py before drawing; "
                          "final result pending"] + warnings,
        "human_confirm": [],
        "notes": "early stub; overwritten by build_result.py at the end of the run",
        "change_log": [{"ts": now_iso(), "event": "stub result.json written by inspect_case.py"}],
    }
    write_json(os.path.join(output_dir, "result.json"), stub)
    return stub


def main(argv):
    case_path = input_dir = outdir = output_dir = answers_path = None
    for i, a in enumerate(argv):
        if a == "--case" and i + 1 < len(argv):
            case_path = argv[i + 1]
        elif a == "--input" and i + 1 < len(argv):
            input_dir = argv[i + 1]
        elif a == "--outdir" and i + 1 < len(argv):
            outdir = argv[i + 1]
        elif a == "--output" and i + 1 < len(argv):
            output_dir = argv[i + 1]
        elif a == "--answers" and i + 1 < len(argv):
            answers_path = argv[i + 1]
    if not (case_path and input_dir and outdir):
        eprint("usage: inspect_case.py --case case.json --input /input "
               "--outdir /app/work/parsed [--output /app/output] [--answers answers.json]")
        return 2

    warnings = []
    case = read_json(case_path, default={}) or {}
    if not case:
        warnings.append("case.json unreadable or empty: %s" % case_path)
    case_id = case.get("case_id") or case.get("id") or case.get("caseId") or "unknown_case"

    os.makedirs(outdir, exist_ok=True)
    texts_dir = os.path.join(outdir, "texts")
    fields_dir = os.path.join(outdir, "case_fields")
    os.makedirs(texts_dir, exist_ok=True)

    # 1) dump long embedded text fields of case.json for reading
    dumped_fields = []
    for key, val in (case.items() if isinstance(case, dict) else []):
        if isinstance(val, str) and len(val) > 400:
            os.makedirs(fields_dir, exist_ok=True)
            fp = os.path.join(fields_dir, "%s.txt" % key)
            write_text(fp, val)
            dumped_fields.append({"field": key, "chars": len(val), "file": fp})

    # 2) inventory + text extraction
    materials = []
    for root, dirs, files in os.walk(input_dir):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for fn in sorted(files):
            path = os.path.join(root, fn)
            rel = os.path.relpath(path, input_dir)
            ext = os.path.splitext(fn)[1].lower()
            entry = {"file": rel, "ext": ext, "bytes": os.path.getsize(path),
                     "role": None, "text_file": None}
            text = None
            if ext == ".pdf":
                text = extract_pdf(path, warnings)
            elif ext in TEXT_EXT:
                text = read_text(path, default=None)
            elif ext in {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}:
                entry["role"] = "reference_bitmap"
                warnings.append("bitmap material %s: OCR/vision not performed by script; "
                                "inspect it with the agent's image capability if relevant" % rel)
            else:
                warnings.append("unhandled material type: %s" % rel)
            if text is not None:
                safe = rel.replace(os.sep, "__").replace("/", "__") + ".txt"
                tp = os.path.join(texts_dir, safe)
                write_text(tp, text)
                entry["text_file"] = tp
                entry["text_chars"] = len(text)
                if len(text.strip()) < 20:
                    warnings.append("material %s yielded almost no text (%d chars); "
                                    "may be scanned/image-only" % (rel, len(text.strip())))
            entry["role"] = entry["role"] or guess_role(fn, (text or "")[:2000])
            materials.append(entry)

    # 3) task.md text
    task_md = None
    for cand in (os.path.join(input_dir, "task.md"), os.path.join(os.path.dirname(case_path), "task.md")):
        if os.path.isfile(cand):
            task_md = cand
            break

    summary = {
        "case_id": case_id,
        "output_contract_fields": contract_fields(case),
        "task_md": task_md,
        "materials_count": len(materials),
        "dumped_case_fields": dumped_fields,
        "warnings": warnings,
        "ts": now_iso(),
    }
    write_json(os.path.join(outdir, "summary.json"), summary)
    write_json(os.path.join(outdir, "materials.json"), {"materials": materials})

    if output_dir:
        os.makedirs(output_dir, exist_ok=True)
        write_stub_result(output_dir, case, warnings)

    if answers_path:
        fields = contract_fields(case)
        skeleton = {
            "status": "partial",
            "result": {f: None for f in fields},
            "evidence": [],
            "uncertainties": [],
            "sources": [],
            "human_confirm": [],
            "notes": "",
            "change_log": [],
        }
        write_json(answers_path, skeleton)

    eprint("[inspect] case_id=%s materials=%d contract_fields=%s warnings=%d"
           % (case_id, len(materials), summary["output_contract_fields"], len(warnings)))
    for w in warnings:
        eprint("[inspect][warn] %s" % w)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
