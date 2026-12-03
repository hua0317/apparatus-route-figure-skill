#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Regression suite for the skill's own scripts (no case data involved).

Builds a synthetic apparatus-flow spec plus matching fake source texts,
then verifies:
  1. the happy path passes check_figure (exit 0);
  2. each of six negative variants is caught at error level (exit 1);
  3. explicitly "inferred" elements downgrade to warnings;
  4. svg_patch applies set-text/set-attr and preserves untouched elements.

Run: python selfcheck.py        (exit 0 = all regressions behave)
"""
import copy
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))

SOURCE_TEXT = ("实验装置由进料罐、计量泵、管式反应器和冷凝器依次串联组成。"
               "氮气经减压阀进入反应器。反应温度控制在350摄氏度。"
               "产物经冷凝器收集，尾气排空。")

BASE_SPEC = {
    "figure_type": "apparatus",
    "title": "合成示例装置流程（自检夹具）",
    "entities": [
        {"id": "E1", "label": "进料罐", "kind": "material",
         "source": {"file": "methods.txt", "quote": "实验装置由进料罐"}},
        {"id": "E2", "label": "计量泵", "kind": "equipment",
         "source": {"file": "methods.txt", "quote": "计量泵"}},
        {"id": "E3", "label": "管式反应器", "kind": "equipment", "note": "350 ℃",
         "source": {"file": "methods.txt", "quote": "反应温度控制在350摄氏度"}},
        {"id": "E4", "label": "冷凝器", "kind": "equipment",
         "source": {"file": "methods.txt", "quote": "产物经冷凝器收集"}},
        {"id": "E5", "label": "产物收集", "kind": "product",
         "source": {"file": "methods.txt", "quote": "产物经冷凝器收集"}},
        {"id": "E6", "label": "尾气", "kind": "waste",
         "source": {"file": "methods.txt", "quote": "尾气排空"}},
    ],
    "connections": [
        {"id": "C1", "from": "E1", "to": "E2", "flow": "liquid",
         "source": {"file": "methods.txt", "quote": "进料罐、计量泵"}},
        {"id": "C2", "from": "E2", "to": "E3", "flow": "liquid",
         "source": {"file": "methods.txt", "quote": "计量泵、管式反应器"}},
        {"id": "C3", "from": "E3", "to": "E4", "flow": "gas",
         "source": {"file": "methods.txt", "quote": "氮气经减压阀进入反应器"}},
        {"id": "C4", "from": "E4", "to": "E5", "flow": "material",
         "source": {"file": "methods.txt", "quote": "产物经冷凝器收集"}},
        {"id": "C5", "from": "E4", "to": "E6", "flow": "waste",
         "source": {"file": "methods.txt", "quote": "尾气排空"}},
    ],
    "steps": [
        {"no": 1, "entity": "E2", "text": "启动计量泵进料",
         "source": {"file": "methods.txt", "quote": "计量泵"}},
        {"no": 2, "entity": "E3", "text": "升温至350摄氏度反应",
         "source": {"file": "methods.txt", "quote": "反应温度控制在350摄氏度"}},
        {"no": 3, "entity": "E4", "text": "冷凝收集产物",
         "source": {"file": "methods.txt", "quote": "产物经冷凝器收集"}},
    ],
}


def run_py(script, args):
    p = subprocess.run([sys.executable, os.path.join(HERE, script)] + args,
                       capture_output=True, text=True)
    return p.returncode, p.stderr


def pipeline(tmp, spec, extra_check_args=None):
    parsed = os.path.join(tmp, "parsed")
    os.makedirs(os.path.join(parsed, "texts"), exist_ok=True)
    with open(os.path.join(parsed, "texts", "methods.txt.txt"), "w", encoding="utf-8") as fh:
        fh.write(SOURCE_TEXT)
    spec_path = os.path.join(tmp, "spec.json")
    with open(spec_path, "w", encoding="utf-8") as fh:
        json.dump(spec, fh, ensure_ascii=False)
    svg_path = os.path.join(tmp, "figure.svg")
    meta_path = os.path.join(tmp, "layout.json")
    rc, err = run_py("svg_render.py", ["--spec", spec_path, "--out", svg_path, "--meta", meta_path])
    if rc != 0:
        return None, None, "render failed: %s" % err
    rc, err = run_py("check_figure.py", ["--spec", spec_path, "--svg", svg_path,
                                         "--meta", meta_path, "--parsed", parsed]
                     + list(extra_check_args or []))
    return rc, err, None


def main():
    fails = []

    def expect(name, cond, extra=""):
        if cond:
            print("[selfcheck] PASS %s" % name)
        else:
            print("[selfcheck] FAIL %s  %s" % (name, extra))
            fails.append(name)

    with tempfile.TemporaryDirectory() as tmp:
        rc, err, fatal = pipeline(os.path.join(tmp, "ok"), BASE_SPEC)
        expect("happy-path passes", rc == 0, err or fatal)

        # 1. fabricated quote
        s = copy.deepcopy(BASE_SPEC)
        s["entities"][1]["source"]["quote"] = "材料里根本没有这句话"
        rc, err, fatal = pipeline(os.path.join(tmp, "fab"), s)
        expect("fabricated quote caught", rc == 1 and "NOT found verbatim" in err, err or fatal)

        # 2. missing source
        s = copy.deepcopy(BASE_SPEC)
        s["entities"][1].pop("source")
        rc, err, fatal = pipeline(os.path.join(tmp, "nosrc"), s)
        expect("missing source caught", rc == 1 and "lacks source" in err, err or fatal)

        # 3. inferred element -> warning only
        s = copy.deepcopy(BASE_SPEC)
        s["entities"][1]["source"] = {"origin": "inferred"}
        rc, err, fatal = pipeline(os.path.join(tmp, "inf"), s)
        expect("inferred element warns only", rc == 0 and "marked inferred" in err, err or fatal)

        # 4. reversed connection (spec tampered after render simulation:
        #    swap endpoints so SVG data-from/to disagree)
        s = copy.deepcopy(BASE_SPEC)
        s["connections"][0]["from"], s["connections"][0]["to"] = "E2", "E1"
        # render regenerates SVG from the same spec, so instead tamper the
        # check target: keep SVG from the good spec, check against swapped spec
        parsed = os.path.join(tmp, "rev", "parsed")
        os.makedirs(os.path.join(parsed, "texts"), exist_ok=True)
        with open(os.path.join(parsed, "texts", "methods.txt.txt"), "w", encoding="utf-8") as fh:
            fh.write(SOURCE_TEXT)
        good_spec = os.path.join(tmp, "rev", "good.json")
        bad_spec = os.path.join(tmp, "rev", "bad.json")
        with open(good_spec, "w", encoding="utf-8") as fh:
            json.dump(BASE_SPEC, fh, ensure_ascii=False)
        with open(bad_spec, "w", encoding="utf-8") as fh:
            json.dump(s, fh, ensure_ascii=False)
        svg_path = os.path.join(tmp, "rev", "figure.svg")
        meta_path = os.path.join(tmp, "rev", "layout.json")
        run_py("svg_render.py", ["--spec", good_spec, "--out", svg_path, "--meta", meta_path])
        rc, err = run_py("check_figure.py", ["--spec", bad_spec, "--svg", svg_path,
                                             "--meta", meta_path, "--parsed", parsed])
        expect("reversed connection caught", rc == 1 and "endpoint mismatch" in err, err)

        # 5. legend mismatch: remove a flow from spec after render
        s = copy.deepcopy(BASE_SPEC)
        s["connections"][4]["flow"] = "material"  # waste flow disappears from spec
        bad_spec2 = os.path.join(tmp, "rev", "bad2.json")
        with open(bad_spec2, "w", encoding="utf-8") as fh:
            json.dump(s, fh, ensure_ascii=False)
        rc, err = run_py("check_figure.py", ["--spec", bad_spec2, "--svg", svg_path,
                                             "--meta", meta_path, "--parsed", parsed])
        expect("legend mismatch caught", rc == 1 and "legend" in err, err)

        # 6. overlap via tampered meta
        s = copy.deepcopy(BASE_SPEC)
        spec_path = os.path.join(tmp, "ovl", "spec.json")
        os.makedirs(os.path.join(tmp, "ovl", "parsed", "texts"), exist_ok=True)
        with open(os.path.join(tmp, "ovl", "parsed", "texts", "methods.txt.txt"), "w", encoding="utf-8") as fh:
            fh.write(SOURCE_TEXT)
        with open(spec_path, "w", encoding="utf-8") as fh:
            json.dump(s, fh, ensure_ascii=False)
        svg2 = os.path.join(tmp, "ovl", "figure.svg")
        meta2 = os.path.join(tmp, "ovl", "layout.json")
        run_py("svg_render.py", ["--spec", spec_path, "--out", svg2, "--meta", meta2])
        with open(meta2, "r", encoding="utf-8") as fh:
            m = json.load(fh)
        m["entities"]["E2"]["x"] = m["entities"]["E1"]["x"]
        m["entities"]["E2"]["y"] = m["entities"]["E1"]["y"]
        with open(meta2, "w", encoding="utf-8") as fh:
            json.dump(m, fh)
        rc, err = run_py("check_figure.py", ["--spec", spec_path, "--svg", svg2,
                                             "--meta", meta2,
                                             "--parsed", os.path.join(tmp, "ovl", "parsed")])
        expect("node overlap caught", rc == 1 and "overlap" in err, err)

        # 2b. note value not backed by source quote: warning by default,
        #     error under --strict-notes
        s = copy.deepcopy(BASE_SPEC)
        s["entities"][2]["note"] = "500 ℃"  # source says 350
        rc, err, fatal = pipeline(os.path.join(tmp, "badnote"), s)
        expect("unsourced note value warns by default",
               rc == 0 and "note value" in err, err or fatal)
        rc, err, fatal = pipeline(os.path.join(tmp, "badnote2"), s, ["--strict-notes"])
        expect("unsourced note value errors in strict mode",
               rc == 1 and "note value" in err, err or fatal)

        # 6a. hyphenated PDF extraction: quote copied pre-hyphenation still
        #     matches (downgraded to warning, not error)
        s = copy.deepcopy(BASE_SPEC)
        parsed_h = os.path.join(tmp, "hyph", "parsed")
        os.makedirs(os.path.join(parsed_h, "texts"), exist_ok=True)
        hyph_text = SOURCE_TEXT.replace("管式反应器", "管式反- 应器")
        with open(os.path.join(parsed_h, "texts", "methods.txt.txt"), "w", encoding="utf-8") as fh:
            fh.write(hyph_text)
        s["entities"][2]["source"]["quote"] = "管式反应器"
        s["entities"][2].pop("note", None)  # note must stay backed by the quote
        spec_h = os.path.join(tmp, "hyph", "spec.json")
        with open(spec_h, "w", encoding="utf-8") as fh:
            json.dump(s, fh, ensure_ascii=False)
        svg_h = os.path.join(tmp, "hyph", "figure.svg")
        meta_h = os.path.join(tmp, "hyph", "layout.json")
        run_py("svg_render.py", ["--spec", spec_h, "--out", svg_h, "--meta", meta_h])
        rc, err = run_py("check_figure.py", ["--spec", spec_h, "--svg", svg_h,
                                             "--meta", meta_h, "--parsed", parsed_h])
        expect("hyphenation-tolerant match warns only",
               rc == 0 and "hyphenation" in err, err)

        # 3b. terminator kinds render and pass
        s = copy.deepcopy(BASE_SPEC)
        s["entities"].insert(0, {"id": "E0", "label": "开始", "kind": "start",
                                 "source": {"file": "methods.txt", "quote": "实验装置由进料罐"}})
        s["entities"].append({"id": "E9", "label": "结束", "kind": "end",
                              "source": {"file": "methods.txt", "quote": "尾气排空"}})
        s["connections"].insert(0, {"id": "C0", "from": "E0", "to": "E1", "flow": "material",
                                    "source": {"file": "methods.txt", "quote": "实验装置由进料罐"}})
        s["connections"].append({"id": "C9", "from": "E6", "to": "E9", "flow": "waste",
                                 "source": {"file": "methods.txt", "quote": "尾气排空"}})
        rc, err, fatal = pipeline(os.path.join(tmp, "term"), s)
        expect("terminator kinds pass", rc == 0, err or fatal)

        # 6b. technical-route mode with phase bands renders and passes
        s = copy.deepcopy(BASE_SPEC)
        s["figure_type"] = "technical_route"
        s["phases"] = [{"stage": 0, "name": "阶段一"}, {"stage": 1, "name": "阶段二"},
                       {"stage": 2, "name": "阶段三"}, {"stage": 3, "name": "阶段四"},
                       {"stage": 4, "name": "阶段五"}]
        rc, err, fatal = pipeline(os.path.join(tmp, "route"), s)
        expect("phases mode passes", rc == 0, err or fatal)

        # 7. svg_patch preserves untouched elements
        patch = {"edits": [
            {"op": "set-text", "id": "node-E1", "value": "进料罐(50 L)"},
            {"op": "set-attr", "id": "edge-C1", "attr": "stroke-width", "value": "3.5"},
        ]}
        patch_path = os.path.join(tmp, "patch.json")
        with open(patch_path, "w", encoding="utf-8") as fh:
            json.dump(patch, fh, ensure_ascii=False)
        edited = os.path.join(tmp, "edited.svg")
        rep_path = os.path.join(tmp, "patch_report.json")
        rc, err = run_py("svg_patch.py", ["--in", svg_path, "--patch", patch_path,
                                          "--out", edited, "--report", rep_path])
        ok = False
        if rc == 0 and os.path.isfile(rep_path):
            with open(rep_path, "r", encoding="utf-8") as fh:
                rep = json.load(fh)
            ok = (rep["status"] == "applied" and rep["census_after"]["ids"] ==
                  rep["census_before"]["ids"])
        expect("svg_patch preserves structure", ok, err)

        # 8. mpl_export fallback produces verified PNG+PDF (skip if no matplotlib)
        try:
            import matplotlib  # noqa: F401
            have_mpl = True
        except ImportError:
            have_mpl = False
        if have_mpl:
            rc, err = run_py("mpl_export.py", ["--svg", svg_path, "--outdir", tmp,
                                               "--basename", "mpl_out", "--dpi", "150"])
            png_ok = os.path.isfile(os.path.join(tmp, "mpl_out.png")) and \
                os.path.getsize(os.path.join(tmp, "mpl_out.png")) > 800
            pdf_ok = os.path.isfile(os.path.join(tmp, "mpl_out.pdf"))
            expect("mpl_export fallback ok", rc == 0 and png_ok and pdf_ok, err)
        else:
            print("[selfcheck] SKIP mpl_export (matplotlib not installed)")

    print("[selfcheck] %s" % ("ALL PASS" if not fails else "FAILURES: %s" % fails))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
