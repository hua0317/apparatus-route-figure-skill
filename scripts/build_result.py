#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Final stage - assemble /app/output/result.json per the task contract.

Merges the agent's answers file with the case's output_contract so that:
  * case_id is always copied from /input/case.json;
  * every field named by output_contract exists in "result" (missing ones
    become null AND are listed under uncertainties - never dropped, never
    fabricated);
  * status / evidence / sources / uncertainties / human_confirm /
    change_log are always present.

answers.json schema (all keys optional except "result"):
{
  "status": "success" | "partial" | "failed",
  "result": {"<contract field>": <value or "@file:/abs/path">, ...},
  "evidence": [{"claim": "...", "source_file": "methods.pdf", "page": 3,
                "locator": "Section 2.1", "quote": "verbatim snippet"}],
  "uncertainties": ["..."],
  "sources": ["file the deliverable relies on", ...],
  "human_confirm": ["items a human must confirm", ...],
  "notes": "free-text run notes",
  "change_log": [{"ts": "...", "event": "..."}]
}

Long deliverables (figure spec JSON, SVG, reports) must NOT be pasted into
answers.json by hand; use "@file:<path>" values and this script inlines
the real UTF-8 content. --include copies evidence artifacts next to
result.json so the output directory is self-contained.

Usage:
  python build_result.py --case /input/case.json \
      --answers /app/work/answers.json --outdir /app/output \
      [--include /app/work/figure_spec.json --include /app/output/figure.svg ...]
"""
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import eprint, now_iso, read_json, read_text, write_json
from inspect_case import contract_fields


def inline_file_refs(result_fields, notes):
    for key, val in list(result_fields.items()):
        path = None
        if isinstance(val, str) and val.startswith("@file:"):
            path = val[len("@file:"):].strip()
        elif isinstance(val, dict) and "@file" in val:
            path = str(val["@file"]).strip()
        if not path:
            continue
        content = read_text(path, default="")
        if content:
            result_fields[key] = content
            notes.append("field '%s' inlined from %s (%d chars)" % (key, path, len(content)))
        else:
            result_fields[key] = None
            notes.append("field '%s': @file target unreadable (%s) -> null" % (key, path))
    return result_fields


def build(case_path, answers_path, outdir, includes=None):
    case = read_json(case_path, default={}) or {}
    answers = read_json(answers_path, default={}) or {}
    case_id = (case.get("case_id") or case.get("id") or case.get("caseId") or "unknown_case")
    fields = contract_fields(case)
    notes = []
    result_fields = inline_file_refs(dict(answers.get("result") or {}), notes)
    missing = []
    for f in fields:
        if f not in result_fields:
            result_fields[f] = None
            missing.append(f)
    uncertainties = list(answers.get("uncertainties") or [])
    if missing:
        uncertainties.append("output_contract fields not provided and set to null: %s"
                             % ", ".join(missing))
    status = answers.get("status") or ("partial" if missing else "success")
    evidence = answers.get("evidence") or []
    for ev in evidence:
        if isinstance(ev, dict) and not (ev.get("page") or ev.get("locator") or ev.get("source_file")):
            uncertainties.append("evidence item without source locator: %s"
                                 % str(ev.get("claim", ev))[:120])
    os.makedirs(outdir, exist_ok=True)
    copied = []
    for src in includes or []:
        if os.path.isfile(src):
            dst = os.path.join(outdir, os.path.basename(src))
            if os.path.abspath(src) != os.path.abspath(dst):
                shutil.copyfile(src, dst)
            copied.append(os.path.basename(dst))
        else:
            notes.append("--include target missing, not copied: %s" % src)
    uncertainties.extend(n for n in notes if "->" in n or "missing" in n)
    final = {
        "case_id": case_id,
        "status": status,
        "result": result_fields,
        "evidence": evidence,
        "sources": answers.get("sources") or [],
        "uncertainties": uncertainties,
        "human_confirm": answers.get("human_confirm") or [],
        "notes": answers.get("notes") or "",
        "change_log": list(answers.get("change_log") or []) + [{
            "ts": now_iso(),
            "event": "result assembled by build_result.py",
            "inlined": [n for n in notes if n.startswith("field")],
            "copied_artifacts": copied,
        }],
    }
    out_path = os.path.join(outdir, "result.json")
    write_json(out_path, final)
    return final, out_path


def main(argv):
    case = answers = outdir = None
    includes = []
    for i, a in enumerate(argv):
        if a == "--case" and i + 1 < len(argv):
            case = argv[i + 1]
        elif a == "--answers" and i + 1 < len(argv):
            answers = argv[i + 1]
        elif a == "--outdir" and i + 1 < len(argv):
            outdir = argv[i + 1]
        elif a == "--include" and i + 1 < len(argv):
            includes.append(argv[i + 1])
    if not (case and answers and outdir):
        eprint("usage: build_result.py --case case.json --answers answers.json "
               "--outdir /app/output [--include file ...]")
        return 2
    final, out_path = build(case, answers, outdir, includes=includes)
    eprint("[result] case_id=%s status=%s fields=%d uncertainties=%d -> %s"
           % (final["case_id"], final["status"], len(final["result"]),
              len(final["uncertainties"]), out_path))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
