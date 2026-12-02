#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared helpers: UTF-8 JSON/text IO, timestamps, stderr logging.

Standard library only. Every script in this skill imports from here so
that behaviour (encoding, error reporting) stays identical across runs.
"""
import json
import os
import sys
import datetime


def eprint(*args):
    sys.stderr.write(" ".join(str(a) for a in args) + "\n")
    sys.stderr.flush()


def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).astimezone().isoformat(timespec="seconds")


def read_text(path, default=None):
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            return fh.read()
    except Exception as exc:  # noqa: BLE001 - honest degradation
        eprint("[common] read_text failed: %s (%s)" % (path, exc))
        return default


def write_text(path, text):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    return path


def read_json(path, default=None):
    txt = read_text(path, default=None)
    if txt is None:
        return default
    try:
        return json.loads(txt)
    except Exception as exc:  # noqa: BLE001
        eprint("[common] read_json failed: %s (%s)" % (path, exc))
        return default


def write_json(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    return path


def norm_ws(text):
    """Whitespace-normalised text for verbatim-quote containment checks."""
    if text is None:
        return ""
    return " ".join(str(text).split())


def which_any(names):
    """Return the first executable found on PATH, or None."""
    import shutil
    for n in names:
        p = shutil.which(n)
        if p:
            return p
    return None
