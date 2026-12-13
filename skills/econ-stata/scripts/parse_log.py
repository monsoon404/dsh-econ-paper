#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Extract structured facts and errors from a Stata batch log.

The generated do-files already write ``results.csv``; this parser is the
independent second source used for debugging and for three-way numeric checks
(paper = table = log).  Stata abbreviates coefficient names to 12 characters in
logs, so always cross-check against ``results.csv`` when a name looks truncated.

Usage
-----
    python parse_log.py job.log
    python parse_log.py job.log --json-out facts.json
    python parse_log.py job.log --errors-only
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

ERROR_RE = re.compile(r"^\s*r\((\d+)\);\s*$", re.M)
NUM = r"[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?"
COEF_RE = re.compile(
    rf"^\s*(\S+)\s*\|\s*({NUM})\s+({NUM})\s+({NUM})\s+({NUM})\s+({NUM})\s+({NUM})\s*$")
STAT_PATTERNS = {
    "N": re.compile(r"Number of obs\s*=\s*([\d,]+)"),
    "r2": re.compile(r"(?<!Uncentered )(?<!Centered )R-squared\s*=\s*([-\d\.]+)"),
    "centered_r2": re.compile(r"Centered R2\s*=\s*([-\d\.]+)"),
    "r2_a": re.compile(r"Adj R-squared\s*=\s*([-\d\.]+)"),
    "within_r2": re.compile(r"Within R-sq\.\s*=\s*([-\d\.]+)"),
    "F": re.compile(r"F\(\s*\d+,\s*\d+\)\s*=\s*([\d\.]+)"),
    "prob_F": re.compile(r"Prob > F\s*=\s*([\d\.]+)"),
    "widstat": re.compile(r"Kleibergen-Paap rk Wald F statistic\):\s*([\d\.]+)"),
    "cdf": re.compile(r"Cragg-Donald Wald F statistic\):\s*([\d\.]+)"),
    "j": re.compile(r"Hansen J statistic[^:]*:\s*([\d\.]+)"),
    "idstat": re.compile(r"Kleibergen-Paap rk LM statistic\):\s*([\d\.]+)"),
    "idp": re.compile(r"Chi-sq\(\d+\) P-val\s*=\s*([\d\.]+)"),
}
MODEL_HEADERS = (
    "HDFE Linear regression", "Linear regression", "IV (2SLS) regression",
    "IV (2SLS) estimation", "IV-GMM regression",
    "Fixed-effects (within) regression",
)
ESTSTO_RE = re.compile(r"^\.\s*eststo\s+([A-Za-z_]\w*)\s*:")


def read_text(path: Path) -> str:
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return path.read_text(encoding=enc).replace("\ufeff", "")
        except UnicodeDecodeError:
            continue
        except OSError:
            return ""
    return ""


def parse(text: str) -> dict:
    lines = text.splitlines()
    errors = []
    for m in ERROR_RE.finditer(text):
        line_no = text[: m.start()].count("\n") + 1
        errors.append({
            "code": int(m.group(1)),
            "line": line_no,
            "context": lines[max(0, line_no - 9): line_no],
        })

    models = []
    current = None
    for line in lines:
        stripped = line.strip()
        m_est = ESTSTO_RE.match(line)
        if m_est:
            current = {"name": m_est.group(1), "header": "", "stats": {},
                       "coefficients": []}
            models.append(current)
            continue
        if any(stripped.startswith(h) for h in MODEL_HEADERS):
            if current is None or current["coefficients"] or current.get("stats"):
                current = {"name": "", "header": stripped, "stats": {},
                           "coefficients": []}
                models.append(current)
            else:
                current["header"] = stripped
            # header lines often carry "Number of obs = ..." on the same line
        if current is None:
            continue
        for key, pat in STAT_PATTERNS.items():
            m = pat.search(line)
            if m and key not in current["stats"]:
                current["stats"][key] = m.group(1).replace(",", "")
        m = COEF_RE.match(line)
        if m:
            term, b, se, t, p, lo, hi = m.groups()
            if term in ("Absorbed", "-------------", "FE"):
                continue
            current["coefficients"].append({
                "term": term, "b": float(b), "se": float(se), "t": float(t),
                "p": float(p), "ci_low": float(lo), "ci_high": float(hi),
            })

    markers = {}
    for line in lines:
        m = re.match(r"^([A-Z][A-Z0-9_]{2,})=(.+)$", line.strip())
        if m:
            markers[m.group(1)] = m.group(2).strip()

    return {
        "completed": "end of do-file" in text,
        "errors": errors,
        "models": models,
        "markers": markers,
        "n_lines": len(lines),
        "tail": lines[-30:],
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="从 Stata 日志提取模型系数、统计量与报错")
    ap.add_argument("log")
    ap.add_argument("--json-out", help="写入 JSON")
    ap.add_argument("--errors-only", action="store_true")
    args = ap.parse_args(argv)

    path = Path(args.log)
    if not path.is_file():
        print(f"[FAIL] 日志不存在: {path}", file=sys.stderr)
        return 2
    facts = parse(read_text(path))
    facts["log"] = str(path)

    if args.json_out:
        Path(args.json_out).write_text(
            json.dumps(facts, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.errors_only:
        if not facts["errors"]:
            print("无 r() 报错")
            return 0
        for err in facts["errors"]:
            print(f"r({err['code']}) at line {err['line']}")
            for c in err["context"]:
                print("  " + c)
        return 1

    print(f"日志: {path}")
    print(f"完成标记 end of do-file: {'是' if facts['completed'] else '否'}")
    print(f"模型块: {len(facts['models'])}  报错: {len(facts['errors'])}")
    for i, model in enumerate(facts["models"], 1):
        stats = " ".join(f"{k}={v}" for k, v in model["stats"].items())
        print(f"\n[M{i}] {model['header']}")
        if stats:
            print("  " + stats)
        for c in model["coefficients"]:
            print(f"  {c['term']:<16} b={c['b']:.6g} se={c['se']:.4g} "
                  f"t={c['t']:.3f} p={c['p']:.4g}")
    if facts["errors"]:
        print("\n报错:")
        for err in facts["errors"]:
            print(f"  r({err['code']}) line {err['line']}")
            for c in err["context"][-4:]:
                print("    " + c)
    if args.json_out:
        print(f"\nJSON 已存: {args.json_out}")
    return 0 if facts["completed"] and not facts["errors"] else 1


if __name__ == "__main__":
    sys.exit(main())
