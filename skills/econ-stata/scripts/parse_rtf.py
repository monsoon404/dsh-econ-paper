#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Parse esttab RTF regression tables into text / JSON / CSV and audit them.

esttab's RTF is the format most Chinese economics theses paste into Word, but
it is not machine-readable.  This parser turns it into rows and performs the
three delivery checks that catch almost every broken table:

1. scientific notation in N (``2.79e+04``) -> missing ``fmt()`` in ``stats()``;
2. an all-empty statistic row -> a wrong e() scalar name (e.g. ``e(jstat)``);
3. inconsistent column counts -> a malformed ``keep()`` / ``stats()`` combo.

Usage
-----
    python parse_rtf.py "表5-2.rtf"
    python parse_rtf.py "表5-2.rtf" --check
    python parse_rtf.py --dir "C:/project/04_output" --json-out tables.json
    python parse_rtf.py "表5-2.rtf" --md
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

CELL_RE = re.compile(r"\{((?:[^{}]|\{[^{}]*\})*)\}\\cell")
SCI_RE = re.compile(r"-?\d+\.?\d*e[+-]\d+", re.IGNORECASE)
UNICODE_RE = re.compile(r"\\u(-?\d+)\s?\??")
ANSI_RE = re.compile(r"\\'[0-9a-fA-F]{2}")
NUM_RE = re.compile(r"^-?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$")


def clean(cell: str) -> str:
    """Strip RTF control words and decode ``\\uNNNN`` Chinese escapes."""
    def _uni(m):
        cp = int(m.group(1))
        if cp < 0:
            cp += 65536
        try:
            return chr(cp)
        except (ValueError, OverflowError):
            return ""

    s = UNICODE_RE.sub(_uni, cell)
    s = ANSI_RE.sub("", s)
    s = re.sub(r"\\[a-zA-Z]+-?\d*\s?", "", s)
    s = s.replace("{", "").replace("}", "")
    return s.strip()


def parse(path: str | Path) -> list[list[str]]:
    raw = Path(path).read_text(encoding="utf-8", errors="replace")
    table = []
    for row in raw.split("\\row"):
        cells = [clean(c) for c in CELL_RE.findall(row)]
        if cells:
            table.append(cells)
    return table


def to_markdown(table: list[list[str]]) -> str:
    if not table:
        return ""
    width = max(len(r) for r in table)
    rows = [r + [""] * (width - len(r)) for r in table]
    out = ["| " + " | ".join(rows[0]) + " |",
           "|" + "|".join(["---"] * width) + "|"]
    out += ["| " + " | ".join(r) + " |" for r in rows[1:]]
    return "\n".join(out)


def audit(table: list[list[str]]) -> list[str]:
    issues = []
    if not table:
        return ["未解析到任何表格行：文件可能不是 esttab 输出，或编码异常"]
    widths = {len(r) for r in table}
    if len(widths) > 1:
        issues.append(f"各行列数不一致 {sorted(widths)}，可能有多余或缺失单元格")
    for i, row in enumerate(table, 1):
        label = row[0] if row else ""
        for j, cell in enumerate(row[1:], 2):
            if SCI_RE.search(cell):
                issues.append(
                    f"第{i}行第{j}列 '{label}' 出现科学计数法 {cell} —— "
                    f"esttab 的 stats() 需补 fmt(%9.0f)")
        # A statistic row that is entirely empty means the e() scalar does not
        # exist.  Error rows are already flagged by the width check.
        if label and len(row) > 2 and all(c == "" for c in row[1:]):
            issues.append(
                f"第{i}行 '{label}' 所有取值为空 —— 统计量名可能不存在"
                f"（ivreg2: Hansen J 用 e(j)、p 用 e(jp)；Stock-Yogo 临界值无标量）")
    return issues


def to_json_obj(path, table):
    return {
        "file": str(path),
        "rows": table,
        "n_rows": len(table),
        "n_cols": max((len(r) for r in table), default=0),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="解析 esttab RTF 表格并做交付前体检")
    ap.add_argument("files", nargs="*", help="RTF 文件")
    ap.add_argument("--dir", help="解析目录下全部 .rtf（优先 表*.rtf）")
    ap.add_argument("--check", action="store_true", help="执行三项体检")
    ap.add_argument("--json-out", help="把所有表写入一个 JSON")
    ap.add_argument("--md", action="store_true", help="输出 Markdown 表格")
    args = ap.parse_args(argv)

    paths: list[str] = []
    if args.dir:
        d = args.dir
        paths += sorted(glob.glob(os.path.join(d, "表*.rtf")))
        if not paths:
            paths += sorted(glob.glob(os.path.join(d, "*.rtf")))
    paths += args.files
    paths = list(dict.fromkeys(p for p in paths if Path(p).is_file()))
    if not paths:
        ap.print_help()
        return 2

    payload = []
    rc = 0
    for p in paths:
        table = parse(p)
        print("=" * 20, Path(p).name, "=" * 20)
        if args.md:
            print(to_markdown(table))
        else:
            for row in table:
                print(" | ".join(row))
        if args.check:
            issues = audit(table)
            print("--- 体检 ---")
            if issues:
                rc = 1
                for it in issues:
                    print("  x", it)
            else:
                print("  OK 无科学计数法、无空统计量行、列数一致")
        print()
        payload.append(to_json_obj(p, table))

    if args.json_out:
        Path(args.json_out).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"JSON 已存: {args.json_out}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
