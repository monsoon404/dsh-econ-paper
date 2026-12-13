#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Check the local Stata installation and the packages this skill relies on.

Usage
-----
    python stata_doctor.py
    python stata_doctor.py --json-out doctor.json
    python stata_doctor.py --check-ssc        # also test SSC reachability

Exit codes: 0 all core checks passed, 1 package(s) missing, 3 Stata not found.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

sys.path.insert(0, str(Path(__file__).resolve().parent))
import stata_run  # noqa: E402

PACKAGES = ["reghdfe", "ftools", "estout", "ivreg2", "ivreghdfe",
            "winsor2", "ranktest", "boottest", "coefplot"]


def build_do(check_ssc: bool) -> str:
    lines = [
        "clear all",
        "set more off",
        'di "STATA_VERSION=" c(stata_version)',
        'di "STATA_FLAVOR=" c(flavor)',
        'di "STATA_OS=" c(os)',
        'di "SYSDIR_PERSONAL=" c(sysdir_personal)',
        'di "SYSDIR_PLUS=" c(sysdir_plus)',
        'di "SYSDIR_SITE=" c(sysdir_site)',
        'di "CWD=" c(pwd)',
        'capture file close _doctor_test',
        'capture file open _doctor_test using "_doctor_write_test.txt", write replace text',
        'local wrc = _rc',
        'if `wrc\' == 0 {',
        '    file write _doctor_test "ok"',
        '    file close _doctor_test',
        '    capture erase "_doctor_write_test.txt"',
        '}',
        'di "WRITE_RC=`wrc\'"',
    ]
    for pkg in PACKAGES:
        lines += [f"capture which {pkg}", f'di "PKG_{pkg}=" _rc']
    if check_ssc:
        lines += [
            "capture ssc describe reghdfe",
            'di "SSC_RC=" _rc',
        ]
    lines += ['di "DOCTOR_DONE"']
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="检查 Stata 与常用实证包")
    ap.add_argument("--stata", help="Stata 可执行文件路径")
    ap.add_argument("--json-out", help="结果写入 JSON")
    ap.add_argument("--check-ssc", action="store_true", help="测试 SSC 是否可访问")
    args = ap.parse_args(argv)

    cands = stata_run.find_stata(args.stata)
    if not cands:
        print("[FAIL] 未找到 Stata。请用 --stata 指定，例如 D:/Stata18/StataMP-64.exe",
              file=sys.stderr)
        return 3

    workdir = Path(tempfile.mkdtemp(prefix="econ_stata_doctor_"))
    do = workdir / "doctor.do"
    do.write_text(build_do(args.check_ssc), encoding="utf-8")
    res = stata_run.run(str(do), timeout=300, stata_exe=str(cands[0]))
    markers = {}
    if res.get("log"):
        text = stata_run.read_text(Path(res["log"]))
        for line in text.splitlines():
            m = re.match(r"^([A-Z][A-Za-z0-9_]{2,})=(.+)$", line.strip())
            if m:
                markers[m.group(1)] = m.group(2).strip()

    packages = {}
    for pkg in PACKAGES:
        rc = markers.get(f"PKG_{pkg}", "1")
        packages[pkg] = {"ok": str(rc) == "0", "which_rc": rc}
    core = ["reghdfe", "ftools", "estout"]
    missing_core = [p for p in core if not packages[p]["ok"]]
    missing_optional = [p for p in PACKAGES if p not in core and not packages[p]["ok"]]

    report = {
        "ok": bool(res.get("ok")) and not missing_core,
        "stata_exe": str(cands[0]),
        "stata_version": markers.get("STATA_VERSION"),
        "flavor": markers.get("STATA_FLAVOR"),
        "os": markers.get("STATA_OS"),
        "sysdir_personal": markers.get("SYSDIR_PERSONAL"),
        "sysdir_plus": markers.get("SYSDIR_PLUS"),
        "cwd": markers.get("CWD"),
        "writable": markers.get("WRITE_RC") == "0",
        "packages": packages,
        "missing_core": missing_core,
        "missing_optional": missing_optional,
        "ssc_reachable": markers.get("SSC_RC") == "0" if args.check_ssc else None,
        "run": {k: res.get(k) for k in ("ok", "reason", "elapsed_sec", "log")},
    }
    if args.json_out:
        Path(args.json_out).write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Stata: {cands[0]}")
    print(f"  版本 {report['stata_version']} / {report['flavor']} / {report['os']}")
    print(f"  可写: {'是' if report['writable'] else '否'}  工作目录: {report['cwd']}")
    print(f"  plus 目录: {report['sysdir_plus']}")
    for pkg in PACKAGES:
        flag = "OK  " if packages[pkg]["ok"] else "MISS"
        print(f"  [{flag}] {pkg}")
    if missing_core:
        print("\n缺少核心包，先运行: ssc install " + " ".join(missing_core), file=sys.stderr)
    if missing_optional:
        print("可选包缺失: " + ", ".join(missing_optional))
    if args.check_ssc:
        print(f"SSC 可访问: {'是' if report['ssc_reachable'] else '否'}")
    if not report["ok"]:
        print("\n[FAIL] Stata 环境未就绪；若日志里出现 license 字样，请先关闭其他 Stata 实例。",
              file=sys.stderr)
        return 1
    print("\n[OK] Stata 环境可用")
    return 0


if __name__ == "__main__":
    sys.exit(main())
