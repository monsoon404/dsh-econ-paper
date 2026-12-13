#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Check the local environment before starting an empirical economics paper.

Verifies Python libraries, Stata, installed econ skills and the network
sources the skills rely on.  Prints a checklist and writes JSON on request.

Usage
-----
    python preflight.py
    python preflight.py --offline --json-out preflight.json
    python preflight.py --stata "D:/Stata18/StataMP-64.exe"

Exit codes: 0 ready, 1 missing a core capability.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import socket
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
TARGETS = [
    ("OpenAlex", "https://api.openalex.org/works?per-page=1", "literature"),
    ("Crossref", "https://api.crossref.org/works?rows=1", "literature"),
    ("WorldBank", "https://api.worldbank.org/v2/country/CHN/"
                  "indicator/NY.GDP.MKTP.CD?format=json&per_page=1", "data"),
    ("NBS easyquery", "https://data.stats.gov.cn/easyquery.htm?m=QueryData", "data"),
    ("CNKI", "https://www.cnki.net/", "literature"),
    ("FRED", "https://fred.stlouisfed.org/graph/fredgraph.csv?id=GDP", "data"),
]


def have(module: str) -> bool:
    return importlib.util.find_spec(module) is not None


def find_stata(explicit=None) -> str | None:
    if explicit and Path(explicit).is_file():
        return explicit
    env = os.environ.get("STATA_EXE")
    if env and Path(env).is_file():
        return env
    if os.name == "nt":
        names = ["StataMP-64.exe", "StataSE-64.exe", "StataBE-64.exe"]
        roots = [os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")]
        for base in roots:
            if not base:
                continue
            try:
                for d in sorted(Path(base).glob("Stata*"), reverse=True):
                    for n in names:
                        if (d / n).is_file():
                            return str(d / n)
            except OSError:
                pass
        for drive in "CDEFG":
            try:
                for d in sorted(Path(f"{drive}:/").glob("Stata*"), reverse=True):
                    for n in names:
                        if (d / n).is_file():
                            return str(d / n)
            except OSError:
                pass
    for n in ("stata-mp", "stata-se", "stata"):
        p = shutil.which(n)
        if p:
            return p
    return None


def probe(url: str, timeout=8) -> dict:
    started = time.time()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read(500).decode("utf-8", "replace")
            status = r.status
    except urllib.error.HTTPError as exc:
        body = exc.read(300).decode("utf-8", "replace")
        status = exc.code
    except Exception as exc:
        return {"status": "ERR", "sec": round(time.time() - started, 1),
                "note": type(exc).__name__, "ok": False}
    note = ""
    if "UrlACL" in body:
        note = "WAF UrlACL 拦截（改用导出文件）"
    elif "<div id=\"app\"" in body and len(body) < 4000:
        note = "JS 空壳（需浏览器登录/人工导出）"
    elif status == 200:
        note = "可访问"
    return {"status": status, "sec": round(time.time() - started, 1),
            "note": note, "ok": status == 200 and not note.startswith("WAF")}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="实证经济学论文环境自检")
    ap.add_argument("--stata", help="Stata 可执行文件")
    ap.add_argument("--offline", action="store_true", help="跳过网络探测")
    ap.add_argument("--json-out", help="写入 JSON")
    args = ap.parse_args(argv)

    py_ok = sys.version_info >= (3, 9)
    libs = {name: have(name) for name in
            ("pandas", "openpyxl", "docx", "lxml", "numpy", "pypdf")}
    stata = find_stata(args.stata)
    skills_root = Path.home() / ".dsh" / "skills"
    installed = sorted(p.name for p in skills_root.glob("econ-*")) if skills_root.is_dir() else []

    net = {}
    if not args.offline:
        for name, url, _area in TARGETS:
            net[name] = probe(url)

    core = {
        "python>=3.9": py_ok,
        "python-docx": libs["docx"],
        "pandas": libs["pandas"],
        "openpyxl": libs["openpyxl"],
        "stata": bool(stata),
        "literature-api": any(net.get(k, {}).get("ok") for k in ("OpenAlex", "Crossref")) if net else None,
    }
    hard_missing = [k for k, v in core.items() if v is False]

    print(f"Python: {sys.version.split()[0]}  ({sys.executable})")
    print(f"  pandas={libs['pandas']} openpyxl={libs['openpyxl']} "
          f"python-docx={libs['docx']} lxml={libs['lxml']} pypdf={libs['pypdf']}")
    print(f"Stata: {stata or '未找到'}")
    print(f"已安装 econ 技能: {', '.join(installed) if installed else '无'}"
          f"  ({skills_root})")
    if net:
        print("\n网络源:")
        for name, res in net.items():
            mark = "OK " if res["ok"] else "BLOCK"
            print(f"  [{mark}] {name:<14} {res['status']}  {res['sec']}s  {res['note']}")
    else:
        print("\n网络源: 已跳过（--offline）")
    print("\n核心能力:")
    for key, val in core.items():
        mark = "SKIP" if val is None else ("OK" if val else "MISS")
        print(f"  [{mark}] {key}")

    report = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "host": socket.gethostname(),
        "python": sys.version.split()[0],
        "python_executable": sys.executable,
        "libraries": libs,
        "stata": stata,
        "installed_econ_skills": installed,
        "network": net,
        "core": core,
        "hard_missing": hard_missing,
        "ok": not hard_missing,
    }
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                       encoding="utf-8")
        print(f"\nJSON: {args.json_out}")

    if hard_missing:
        print("\n[FAIL] 缺少核心能力: " + ", ".join(hard_missing))
        print("建议：")
        if not libs["pandas"] or not libs["openpyxl"]:
            print("  - 数据脚本需要 pandas/openpyxl：python -m pip install pandas openpyxl")
        if not libs["docx"]:
            print("  - 论文排版需要 python-docx：python -m pip install python-docx")
        if not stata:
            print("  - 回归需要 Stata：安装后用 --stata 指定 StataMP-64.exe")
        return 1
    print("\n[OK] 环境满足四个技能的核心需求")
    return 0


if __name__ == "__main__":
    sys.exit(main())
