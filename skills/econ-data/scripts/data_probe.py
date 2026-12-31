#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Profile a panel dataset before cleaning: shape, missingness, outliers, keys.

This is the "look before you cut" step.  It never modifies data; it writes a
JSON profile and a readable Markdown report so the cleaning decisions (and
their justification) can go straight into the thesis appendix.

Usage
-----
    python data_probe.py panel.xlsx --sheet 回归面板 --key stkcd,year
    python data_probe.py panel.csv --key stkcd,year --bounds "{\"rd\":{\"max\":100}}"
    python data_probe.py panel.csv --md profile.md --json-out profile.json

Requires pandas; Excel also needs openpyxl.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass


def _need_pandas():
    try:
        import pandas as pd  # noqa: F401
        return pd
    except ImportError:
        print("[FAIL] 需要 pandas。请用带 pandas 的 Python，或先运行:\n"
              "  python -m pip install pandas openpyxl", file=sys.stderr)
        raise SystemExit(3)


def _read_csv_typed(path: Path, enc: str):
    """读 CSV 时保留前导零代码列（如 stkcd=000001），其余列按数值推断。

    直接 pd.read_csv 会把 "000001" 推断成整数 1，体检报告里股票代码全错、
    面板个体数也可能算错；这里先全列按字符串读，再逐列判断能否转数值。
    """
    pd = _need_pandas()
    raw = pd.read_csv(path, encoding=enc, dtype=str)
    data = {}
    for c in raw.columns:
        s = raw[c].astype("string")
        nn = s.dropna()
        if len(nn) == 0:
            data[c] = pd.to_numeric(s, errors="coerce")
            continue
        has_leading_zero = bool(nn.str.match(r"^0\d+$").any())
        conv = pd.to_numeric(s, errors="coerce")
        if (not has_leading_zero) and conv.notna().sum() >= max(1, int(len(nn) * 0.8)):
            data[c] = conv
        else:
            data[c] = s
    return pd.DataFrame(data)


def load_frame(path: Path, sheet=None, encoding=None):
    pd = _need_pandas()
    suffix = path.suffix.lower()
    if suffix in (".xlsx", ".xlsm", ".xls"):
        return pd.read_excel(path, sheet_name=sheet if sheet is not None else 0)
    if suffix in (".dta",):
        return pd.read_stata(path)
    for enc in ([encoding] if encoding else ["utf-8-sig", "utf-8", "gb18030"]):
        try:
            return _read_csv_typed(path, enc)
        except UnicodeDecodeError:
            continue
    return _read_csv_typed(path, "latin-1")


def py(v):
    """JSON-safe scalar."""
    try:
        import numpy as np
        if isinstance(v, (np.integer,)):
            return int(v)
        if isinstance(v, (np.floating,)):
            return None if np.isnan(v) else float(v)
        if isinstance(v, (np.bool_,)):
            return bool(v)
    except Exception:
        pass
    if v is None:
        return None
    if isinstance(v, float) and v != v:
        return None
    if isinstance(v, float):
        return round(v, 6)
    return v


def profile(df, key=None, time=None, bounds=None):
    pd = _need_pandas()
    n, m = df.shape
    out = {
        "rows": int(n), "cols": int(m),
        "columns": [],
        "duplicate_rows": int(df.duplicated().sum()),
        "warnings": [],
        "panel": None,
    }
    key = [k for k in (key or []) if k in df.columns]
    for col in df.columns:
        s = df[col]
        numeric = pd.api.types.is_numeric_dtype(s)
        rec = {
            "name": str(col),
            "dtype": str(s.dtype),
            "missing": int(s.isna().sum()),
            "missing_pct": round(float(s.isna().mean() * 100), 2) if n else 0.0,
            "unique": int(s.nunique(dropna=True)),
        }
        if numeric:
            d = s.dropna()
            rec["numeric"] = True
            if len(d):
                qs = d.quantile([0, .01, .05, .25, .5, .75, .95, .99, 1]).tolist()
                rec.update({
                    "min": py(qs[0]), "p1": py(qs[1]), "p5": py(qs[2]),
                    "p25": py(qs[3]), "p50": py(qs[4]), "p75": py(qs[5]),
                    "p95": py(qs[6]), "p99": py(qs[7]), "max": py(qs[8]),
                    "mean": py(d.mean()), "sd": py(d.std()),
                    "zeros": int((d == 0).sum()), "negatives": int((d < 0).sum()),
                })
        else:
            rec["numeric"] = False
            top = s.astype(str).value_counts().head(5)
            rec["top"] = {str(k): int(v) for k, v in top.items()}
        out["columns"].append(rec)

    idcol = key[0] if len(key) >= 1 else None
    if idcol and time and time in df.columns:
        d = df[[idcol, time]].dropna()
        n_ids = d[idcol].nunique()
        years = sorted(d[time].dropna().unique().tolist())
        per_id = d.groupby(idcol)[time].nunique()
        out["panel"] = {
            "id": idcol, "time": time, "n_ids": int(n_ids),
            "n_periods": int(len(years)),
            "time_min": py(years[0]) if years else None,
            "time_max": py(years[-1]) if years else None,
            "balanced_ids": int((per_id == len(years)).sum()),
            "unbalanced_ids": int((per_id < len(years)).sum()),
            "median_periods_per_id": float(per_id.median()) if len(per_id) else None,
        }

    if key:
        dup = int(df.duplicated(subset=key).sum())
        out["duplicate_keys"] = dup
        if dup:
            out["warnings"].append(
                f"({', '.join(key)}) 有 {dup} 条重复观测；merge 前必须去重，否则 1:1 会报错")
    if out["duplicate_rows"]:
        out["warnings"].append(f"存在 {out['duplicate_rows']} 条整行重复")

    for rec in out["columns"]:
        if rec["missing_pct"] >= 30:
            out["warnings"].append(
                f"{rec['name']} 缺失 {rec['missing_pct']}%，插值/填补会主导结果，优先保留缺失")
        if rec["numeric"] and rec.get("unique") == 1:
            out["warnings"].append(f"{rec['name']} 为常量，回归中会被自动剔除")
        if rec["numeric"] and rec.get("max") is not None and rec.get("p99") not in (None, 0):
            try:
                if abs(rec["max"]) > 1e6 and abs(rec["p99"]) < 1e3:
                    out["warnings"].append(
                        f"{rec['name']} max={rec['max']} 远大于 p99={rec['p99']}，先查是否单位/录入错误")
            except TypeError:
                pass

    for var, rule in (bounds or {}).items():
        if var not in df.columns:
            out["warnings"].append(f"边界规则引用了不存在的变量 {var}")
            continue
        s = df[var]
        if not pd.api.types.is_numeric_dtype(s):
            continue
        lo, hi = rule.get("min"), rule.get("max")
        bad = 0
        if lo is not None:
            bad += int((s < lo).sum())
        if hi is not None:
            bad += int((s > hi).sum())
        if bad:
            out["warnings"].append(
                f"{var} 有 {bad} 个观测超出经济边界 [{lo}, {hi}]，应置缺失而非缩尾")
    return out


def to_markdown(prof, title):
    lines = [f"# 数据体检：{title}", "",
             f"- 行数：{prof['rows']}  列数：{prof['cols']}",
             f"- 整行重复：{prof['duplicate_rows']}"]
    if prof.get("panel"):
        p = prof["panel"]
        lines.append(f"- 面板：{p['n_ids']} 个个体 × {p['n_periods']} 期"
                     f"（{p['time_min']}–{p['time_max']}），"
                     f"平衡个体 {p['balanced_ids']}，非平衡 {p['unbalanced_ids']}")
    if prof["warnings"]:
        lines += ["", "## 警告", ""] + [f"- {w}" for w in prof["warnings"]]
    lines += ["", "## 变量（均值/标准差可直接用于论文描述性统计表）", "",
              "| 变量 | 类型 | 缺失% | 唯一值 | 均值 | 标准差 | 最小 | p1 | 中位 | p99 | 最大 |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
    def f(v, spec=".4g"):
        return "-" if v is None else format(v, spec)

    for c in prof["columns"]:
        if c["numeric"]:
            lines.append(
                f"| {c['name']} | {c['dtype']} | {c['missing_pct']} | {c['unique']} | "
                f"{f(c.get('mean'))} | {f(c.get('sd'))} | "
                f"{c.get('min')} | {c.get('p1')} | {c.get('p50')} | {c.get('p99')} | {c.get('max')} |")
        else:
            lines.append(f"| {c['name']} | {c['dtype']} | {c['missing_pct']} | {c['unique']} | - | - | - | - | - | - | - |")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="面板数据体检（只读，不改数据）")
    ap.add_argument("data")
    ap.add_argument("--sheet", help="Excel sheet 名或序号")
    ap.add_argument("--encoding", help="CSV 编码")
    ap.add_argument("--key", help="唯一键，逗号分隔，如 stkcd,year")
    ap.add_argument("--time", help="时间变量（默认取 key 的第二列）")
    ap.add_argument("--bounds", help='JSON 边界，如 {"rd":{"max":100},"Lev":{"min":0,"max":1}}')
    ap.add_argument("--bounds-file", help="边界规则 JSON 文件（推荐，避免 shell 引号问题）")
    ap.add_argument("--json-out", help="写入 JSON")
    ap.add_argument("--md", help="写入 Markdown 报告")
    args = ap.parse_args(argv)

    path = Path(args.data)
    if not path.is_file():
        print(f"[FAIL] 文件不存在: {path}", file=sys.stderr)
        return 2
    try:
        if args.bounds_file:
            bounds = json.loads(Path(args.bounds_file).read_text(encoding="utf-8-sig"))
        else:
            bounds = json.loads(args.bounds) if args.bounds else {}
    except (json.JSONDecodeError, OSError) as exc:
        print(f"[FAIL] 边界规则读取失败: {exc}", file=sys.stderr)
        return 2

    df = load_frame(path, args.sheet, args.encoding)
    keys = [k.strip() for k in (args.key or "").split(",") if k.strip()]
    tcol = args.time or (keys[1] if len(keys) > 1 else None)
    prof = profile(df, keys, tcol, bounds)
    prof["file"] = str(path.resolve())
    prof["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    prof["generated_at"] = datetime.now().isoformat(timespec="seconds")

    print(f"数据: {path.name}  {prof['rows']} 行 × {prof['cols']} 列")
    if prof.get("panel"):
        p = prof["panel"]
        print(f"面板: {p['n_ids']} 个体 × {p['n_periods']} 期，非平衡 {p['unbalanced_ids']}")
    print(f"警告: {len(prof['warnings'])} 条")
    for w in prof["warnings"]:
        print("  ! " + w)
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(prof, ensure_ascii=False, indent=2),
                                       encoding="utf-8")
        print(f"JSON: {args.json_out}")
    if args.md:
        Path(args.md).write_text(to_markdown(prof, path.name), encoding="utf-8")
        print(f"报告: {args.md}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
