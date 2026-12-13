#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Normalize common Chinese data-vendor exports into a tidy panel CSV.

Vendors such as CSMAR, Wind and the NBS data portal require a login and export
files with idiosyncratic layouts: a second Chinese label row, years spread
across columns, units embedded in headers, or ``--`` as a missing marker.
This importer handles the common shapes and writes a codebook so the
transformation is auditable.

Usage
-----
    python import_exports.py raw.xlsx --format auto --out tidy.csv
    python import_exports.py csmar.xlsx --format csmar --out panel.csv
    python import_exports.py wind.xlsx --format wind --long --out wind_long.csv
    python import_exports.py nbs.xlsx --format nbs --out macro.csv

Formats
-------
csmar : one row per firm-period, English field names in row 1, Chinese labels
        in row 2 (dropped), ``Accper`` as the date.
wind  : wide by year (``Wind代码``/``证券代码`` + year columns) or long.
nbs   : indicator in column 1, unit in column 2, years as columns.

Requires pandas; Excel also needs openpyxl.
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

CJK = re.compile(r"[\u4e00-\u9fff]")
YEAR_COL = re.compile(r"^(19|20)\d{2}$")
MISSING_TOKENS = {"--", "—", "-", "", "na", "n/a", "nan", "null", "None", "..."}

CSMAR_MAP = {
    "Stkcd": "stkcd", "stkcd": "stkcd", "证券代码": "stkcd", "股票代码": "stkcd",
    "ShortName": "name", "证券简称": "name", "股票简称": "name",
    "Accper": "date", "统计截止日期": "date", "日期": "date",
    "Indcd": "industry", "行业代码": "industry",
    "Typrep": "report_type", "报表类型": "report_type",
}
WIND_MAP = {
    "Wind代码": "code", "证券代码": "code", "代码": "code",
    "证券简称": "name", "名称": "name", "时间": "date", "日期": "date",
}
NBS_INDICATOR_NAMES = {"指标", "指标名称", "统计指标", "地区", "指标名称（单位）"}


def _need_pandas():
    try:
        import pandas as pd
        return pd
    except ImportError:
        print("[FAIL] 需要 pandas。请用带 pandas 的 Python，或先运行:\n"
              "  python -m pip install pandas openpyxl", file=sys.stderr)
        raise SystemExit(3)


def cell_str(v) -> str:
    """Excel turns 2010 into 2010.0; keep year-like headers clean."""
    if v is None:
        return ""
    if isinstance(v, float) and v == v and v.is_integer():
        return str(int(v))
    try:
        import pandas as pd
        if pd.isna(v):
            return ""
    except Exception:
        pass
    return str(v).strip()


def read_raw(path: Path, sheet=None):
    pd = _need_pandas()
    if path.suffix.lower() in (".xlsx", ".xlsm", ".xls"):
        return pd.read_excel(path, sheet_name=sheet if sheet is not None else 0, header=None)
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return pd.read_csv(path, header=None, encoding=enc, dtype=object)
        except UnicodeDecodeError:
            continue
    return pd.read_csv(path, header=None, encoding="latin-1", dtype=object)


def is_label_row(row) -> bool:
    vals = [cell_str(v) for v in row if cell_str(v) and cell_str(v).lower() != "nan"]
    if not vals:
        return False
    cjk = sum(bool(CJK.search(v)) for v in vals)
    return cjk / len(vals) >= 0.5


def frame_from_raw(raw):
    """Use row 0 as header; drop a following all-Chinese label row if present."""
    pd = _need_pandas()
    header = [cell_str(x) for x in raw.iloc[0].tolist()]
    body = raw.iloc[1:].copy()
    body.columns = header
    if len(body) and is_label_row(body.iloc[0]):
        body = body.iloc[1:]
    body = body.dropna(how="all").reset_index(drop=True)
    return body


def sniff(raw) -> str:
    head = " ".join(cell_str(x) for x in raw.iloc[:2].values.flatten())
    row0 = [cell_str(x) for x in raw.iloc[0].tolist()]
    years = sum(bool(YEAR_COL.match(x)) for x in row0)
    if re.search(r"Stkcd|Accper|证券代码|统计截止", head, re.I):
        return "csmar"
    if any(x in NBS_INDICATOR_NAMES for x in row0[:2]) and years >= 2:
        return "nbs"
    if re.search(r"Wind代码|证券代码|证券简称", head) or years >= 2:
        return "wind"
    return "generic"


def standardize_columns(df, mapping):
    rename, units, codebook = {}, {}, []
    used = {}
    for c in df.columns:
        key = str(c).strip()
        if key in mapping:
            std = mapping[key]
            codebook.append({"original": key, "standardized": std, "unit": "", "note": ""})
        else:
            m = re.search(r"[（(]([^）)]+)[）)]\s*$", key)
            unit = m.group(1) if m else ""
            clean = re.sub(r"[（(][^）)]+[）)]\s*$", "", key).strip()
            std = clean if clean else key
            units[std] = unit
            codebook.append({"original": key, "standardized": std, "unit": unit, "note": ""})
        # A vendor file may contain both the English field and the Chinese label
        # as separate columns; keep both by suffixing the duplicate.
        base = std
        if base in used:
            used[base] += 1
            std = f"{base}_{used[base]}"
            codebook[-1]["standardized"] = std
            codebook[-1]["note"] = "重名列，已加后缀"
        else:
            used[base] = 1
        rename[c] = std
    return df.rename(columns=rename), units, codebook


def coerce_numeric(df):
    pd = _need_pandas()
    keep_str = {"stkcd", "code", "name", "date", "industry", "report_type",
                "indicator", "unit"}
    for c in df.columns:
        if c in keep_str or pd.api.types.is_numeric_dtype(df[c]):
            continue
        s = df[c].map(lambda v: None if str(v).strip() in MISSING_TOKENS else v)
        conv = pd.to_numeric(s, errors="coerce")
        # Only accept the numeric conversion if it does not destroy most values
        if conv.notna().sum() >= max(1, int(s.notna().sum() * 0.8)):
            df[c] = conv
    return df


def add_year(df, date_col="date"):
    pd = _need_pandas()
    if date_col not in df.columns:
        return df, []
    try:
        dt = pd.to_datetime(df[date_col], errors="coerce", format="mixed")
    except (TypeError, ValueError):
        dt = pd.to_datetime(df[date_col], errors="coerce")
    df["year"] = dt.dt.year.astype("Int64")
    df[date_col] = dt.dt.strftime("%Y-%m-%d")
    return df, [{"original": date_col, "standardized": "year", "unit": "年",
                 "note": "由统计截止日期派生"}]


def handle_csmar(raw):
    df = frame_from_raw(raw)
    df, units, cb = standardize_columns(df, CSMAR_MAP)
    df, extra = add_year(df)
    return coerce_numeric(df), units, cb + extra


def handle_wind(raw, force_long=False):
    pd = _need_pandas()
    df = frame_from_raw(raw)
    df, units, cb = standardize_columns(df, WIND_MAP)
    year_cols = [c for c in df.columns if YEAR_COL.match(str(c))]
    id_cols = [c for c in ("code", "name", "date") if c in df.columns]
    if len(year_cols) >= 2 and (force_long or True):
        long = df.melt(id_vars=id_cols, value_vars=year_cols,
                       var_name="year", value_name="value")
        long["year"] = pd.to_numeric(long["year"], errors="coerce").astype("Int64")
        long["value"] = pd.to_numeric(long["value"], errors="coerce")
        return long.dropna(subset=["year"]), units, cb + [
            {"original": ",".join(year_cols[:3]) + "...", "standardized": "year",
             "unit": "年", "note": "宽表按年份熔化为长表"}]
    return coerce_numeric(df), units, cb


def handle_nbs(raw):
    pd = _need_pandas()
    df = frame_from_raw(raw)
    cols = [cell_str(c) for c in df.columns]
    df.columns = cols
    first = cols[0]
    unit_col = next((c for c in cols[1:3] if c in ("单位", "计量单位", "单位名称")), None)
    year_cols = [c for c in cols if YEAR_COL.match(c)]
    if not year_cols:
        raise ValueError("未发现年份列，导出格式可能变化；请检查表头或改用 --format generic")
    id_vars = [c for c in (first, unit_col) if c]
    long = df.melt(id_vars=id_vars, value_vars=year_cols,
                   var_name="year", value_name="value")
    long = long.rename(columns={first: "indicator", unit_col: "unit"} if unit_col else {first: "indicator"})
    long["year"] = pd.to_numeric(long["year"], errors="coerce").astype("Int64")
    long["value"] = pd.to_numeric(long["value"], errors="coerce")
    cb = [{"original": first, "standardized": "indicator", "unit": "", "note": ""}]
    if unit_col:
        cb.append({"original": unit_col, "standardized": "unit", "unit": "", "note": ""})
    cb.append({"original": ",".join(year_cols[:3]) + "...", "standardized": "year",
               "unit": "年", "note": "宽表熔化"})
    return long.dropna(subset=["year"]), {}, cb


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="把 CSMAR/Wind/国家统计局导出文件转成整洁面板")
    ap.add_argument("input")
    ap.add_argument("--sheet", help="Excel sheet")
    ap.add_argument("--format", default="auto", choices=["auto", "csmar", "wind", "nbs", "generic"])
    ap.add_argument("--long", action="store_true", help="对年份宽表做熔化")
    ap.add_argument("--out", required=True, help="输出 CSV")
    ap.add_argument("--codebook", help="变量对照 CSV（默认同目录 *.codebook.csv）")
    args = ap.parse_args(argv)

    path = Path(args.input)
    if not path.is_file():
        print(f"[FAIL] 文件不存在: {path}", file=sys.stderr)
        return 2
    raw = read_raw(path, args.sheet)
    fmt = sniff(raw) if args.format == "auto" else args.format
    try:
        if fmt == "csmar":
            df, units, cb = handle_csmar(raw)
        elif fmt == "wind":
            df, units, cb = handle_wind(raw, args.long)
        elif fmt == "nbs":
            df, units, cb = handle_nbs(raw)
        else:
            df = frame_from_raw(raw)
            df, units, cb = standardize_columns(df, {})
            df = coerce_numeric(df)
            if args.long:
                year_cols = [c for c in df.columns if YEAR_COL.match(str(c))]
                if len(year_cols) >= 2:
                    id_cols = [c for c in df.columns if c not in year_cols]
                    df = df.melt(id_vars=id_cols, value_vars=year_cols,
                                 var_name="year", value_name="value")
                    df["year"] = pd.to_numeric(df["year"], errors="coerce").astype("Int64")
                    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    except (KeyError, ValueError) as exc:
        print(f"[FAIL] 解析失败（{fmt}）: {exc}", file=sys.stderr)
        return 2

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out, index=False, encoding="utf-8-sig")
    cb_path = Path(args.codebook) if args.codebook else out.with_suffix(".codebook.csv")
    with cb_path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["original", "standardized", "unit", "note"])
        w.writeheader()
        w.writerows(cb)
    print(f"格式: {fmt} -> {df.shape[0]} 行 × {df.shape[1]} 列")
    print(f"[OK] {out}")
    print(f"     变量对照 {cb_path}")
    if fmt in ("wind", "nbs"):
        print("提示: 已按年份熔化；做面板回归前请检查 id/year/value 的缺失与单位。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
