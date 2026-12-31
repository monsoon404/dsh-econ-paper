#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Config-driven panel cleaning that keeps an audit trail.

Order matters and is fixed here on purpose:

    load -> dtypes -> merges -> derive -> leave-one-out IV -> filters
         -> economic bounds -> winsorize -> explicit fills -> panel checks

Winsorizing **after** every merge is the single most important rule: otherwise
newly merged extreme values escape the treatment while the paper still claims
"all continuous variables are winsorized at 1/99".

The script never silently fills missing values: a fill requires an explicit
``reason`` in the config and is recorded in ``clean_log.json``.

Usage
-----
    python clean_panel.py config.json
    python clean_panel.py config.json --dry-run
    python clean_panel.py --example > clean_config.example.json

See ``assets/clean_config.example.json`` for the full schema.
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

EXAMPLE = {
    "input": "C:/project/02_data/raw/panel.xlsx",
    "sheet": "回归面板",
    "output": "C:/project/02_data/clean/panel_clean.csv",
    "id": "stkcd",
    "time": "year",
    "dtypes": {"stkcd": "str"},
    "merge": [
        {"path": "C:/project/02_data/raw/aux.xlsx", "sheet": "Sheet1",
         "on": ["stkcd", "year"], "how": "left", "keep": ["digital"],
         "drop_duplicates": True}
    ],
    "derive": [{"name": "ln_size", "expr": "log(Size)"}],
    "loo": [{"name": "IV_serv", "var": "service_ratio", "by": ["ind2n", "year"]}],
    "filters": [{"name": "剔除疫情三年", "expr": "year < 2020 or year > 2022"}],
    "bounds": {"Lev": {"min": 0, "max": 1}, "rd": {"max": 100}},
    "winsorize": {"vars": ["ROA", "Growth", "TobinQ"], "lower": 1, "upper": 99},
    "fill": {},
    "labels": {"tfp": "全要素生产率（LP 法）", "service_ratio": "服务化程度"},
}


def _need_pandas():
    try:
        import pandas as pd
        return pd
    except ImportError:
        print("[FAIL] 需要 pandas。请用带 pandas 的 Python，或先运行:\n"
              "  python -m pip install pandas openpyxl", file=sys.stderr)
        raise SystemExit(3)


def _stata_varname(name: str) -> str:
    """Stata 变量名：<=32 字符，字母/下划线开头，只含字母数字下划线。"""
    import re
    s = re.sub(r"[^0-9A-Za-z_]", "_", str(name))
    if not s or s[0].isdigit():
        s = "v_" + s
    return s[:32]


def load_frame(path: str, sheet=None, encoding=None, dtypes=None):
    """读取输入表。dtypes 为 {列名: "str"} 时在**读取阶段**生效。

    必须在 read_csv 时就指定字符串列，否则 "000001" 会先被推断成整数 1，
    事后再 astype(str) 只能得到 "1"，前导零已经丢失（CSMAR 股票代码常见）。
    """
    pd = _need_pandas()
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(path)
    dtype_map = {k: str for k, v in (dtypes or {}).items() if str(v).lower() == "str"}
    suffix = p.suffix.lower()
    if suffix in (".xlsx", ".xlsm", ".xls"):
        return pd.read_excel(p, sheet_name=sheet if sheet is not None else 0,
                             dtype=dtype_map or None)
    if suffix == ".dta":
        return pd.read_stata(p)
    for enc in ([encoding] if encoding else ["utf-8-sig", "utf-8", "gb18030"]):
        try:
            use_dtype = None
            if dtype_map:
                head = pd.read_csv(p, nrows=0, encoding=enc)
                use_dtype = {k: v for k, v in dtype_map.items() if k in head.columns} or None
            return pd.read_csv(p, encoding=enc, dtype=use_dtype)
        except UnicodeDecodeError:
            continue
    return pd.read_csv(p, encoding="latin-1")


def write_frame(df, path: str, labels=None, log=None):
    """扩展名决定输出格式：.xlsx / .dta / 其他按 CSV（UTF-8-SIG）。

    .dta 写入 Stata 118 格式（支持中文变量标签），并把 labels 写成变量标签；
    若列名不是合法 Stata 变量名则按规则改名并在 clean_log 里记一条警告。
    """
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    suffix = p.suffix.lower()
    if suffix in (".xlsx", ".xlsm"):
        df.to_excel(p, index=False)
        return
    if suffix == ".dta":
        out = df.copy()
        rename, applied_labels = {}, {}
        for c in out.columns:
            new = _stata_varname(c)
            if new in out.columns and new != c:
                new = _stata_varname(f"{c}_v")
            if new != c:
                rename[c] = new
            lab = (labels or {}).get(c)
            if lab:
                applied_labels[new] = str(lab)[:80]
        if rename:
            out = out.rename(columns=rename)
            if log is not None:
                log.setdefault("warnings", []).append(
                    f"输出 .dta 时以下列名不是合法 Stata 变量名，已改名: {rename}")
        # 字符串列中的空字符串在 Stata 里就是普通字符串缺失，pandas 会处理
        out.to_stata(p, write_index=False, version=118,
                     variable_labels=applied_labels or None)
        return
    df.to_csv(p, index=False, encoding="utf-8-sig")


def _cast_for_merge(left, right, on, log):
    """让两表的合并键可比：数值↔字符串、以及不补零的数字代码。

    典型场景：主表 stkcd 为字符串 "000036"，附表来自 Excel 数值列 36 或
    字符串 "36"。不处理会 0% 匹配且只在日志里留一条警告。字符串一侧若是
    定宽数字代码，数值/短代码一侧左侧补零到同一宽度。
    """
    pd = _need_pandas()
    for col in on:
        if col not in left or col not in right:
            continue
        lt, rt = left[col].dtype, right[col].dtype
        lnum, rnum = pd.api.types.is_numeric_dtype(left[col]), pd.api.types.is_numeric_dtype(right[col])

        if not (lnum or rnum):
            # 两边都是字符串：只有“纯数字且宽度不一致”时才补零对齐
            lv = left[col].dropna().astype(str).str.strip()
            rv = right[col].dropna().astype(str).str.strip()
            if lv.empty or rv.empty:
                continue
            if not (lv.str.isdigit().all() and rv.str.isdigit().all()):
                continue
            widths = set(lv.str.len()) | set(rv.str.len())
            if len(widths) <= 1:
                continue
            width = max(widths)
            left[col] = left[col].map(
                lambda v: "" if pd.isna(v) else str(v).strip().zfill(width))
            right[col] = right[col].map(
                lambda v: "" if pd.isna(v) else str(v).strip().zfill(width))
            log.append({"step": "merge_type_cast", "column": col,
                        "from": [str(lt), str(rt)], "to": "string", "zero_pad_width": width})
            continue

        if lnum and rnum:
            continue

        # 一边数值一边字符串：统一成字符串，并按字符串侧定宽代码补零
        width = 0
        for s, isnum in ((left[col], lnum), (right[col], rnum)):
            if isnum:
                continue
            vals = [str(v).strip() for v in s.dropna().unique() if str(v).strip().isdigit()]
            if vals and len({len(v) for v in vals}) == 1 and len(vals[0]) > 1:
                width = max(width, len(vals[0]))
            elif vals:
                width = max(width, max(len(v) for v in vals))

        def as_key(s, isnum):
            if isnum:
                def fmt(v):
                    if pd.isna(v):
                        return ""
                    if isinstance(v, float) and v.is_integer():
                        v = int(v)
                    t = str(v).strip()
                    return t.zfill(width) if width and t.isdigit() else t
                return s.map(fmt)
            return s.map(lambda v: "" if pd.isna(v) else str(v).strip())

        left[col] = as_key(left[col], lnum)
        right[col] = as_key(right[col], rnum)
        log.append({"step": "merge_type_cast", "column": col,
                    "from": [str(lt), str(rt)], "to": "string", "zero_pad_width": width})


def clean(cfg: dict, dry_run=False) -> tuple:
    pd = _need_pandas()
    log = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "input": cfg["input"],
        "config": cfg,
        "steps": [],
        "warnings": [],
    }
    df = load_frame(cfg["input"], cfg.get("sheet"), cfg.get("encoding"), cfg.get("dtypes"))
    df.columns = [str(c).strip() for c in df.columns]
    log["rows_loaded"] = int(len(df))
    log["input_sha256"] = hashlib.sha256(Path(cfg["input"]).read_bytes()).hexdigest()[:16]

    for col, dtype in (cfg.get("dtypes") or {}).items():
        if col not in df.columns:
            log["warnings"].append(f"dtypes 引用了不存在的列 {col}")
            continue
        before = int(df[col].isna().sum())
        if dtype == "str":
            df[col] = df[col].map(lambda v: "" if pd.isna(v) else
                                  (str(int(v)) if isinstance(v, float) and v.is_integer() else str(v).strip()))
        elif dtype in ("float", "int"):
            df[col] = pd.to_numeric(df[col], errors="coerce")
        after = int(df[col].isna().sum())
        if after > before:
            log["warnings"].append(f"{col} 转 {dtype} 新增 {after - before} 个缺失")

    # ---- merges (before winsorizing) ----
    for i, spec in enumerate(cfg.get("merge") or [], 1):
        on_cols = spec.get("on") or [cfg["id"], cfg["time"]]
        # 主表键为字符串（如 "000036"）时，附表键也必须在读取阶段按字符串读入，
        # 否则附表的 000036 会先被推断成 36，合并匹配率变 0。
        aux_dtypes = {c: "str" for c in on_cols
                      if c in df.columns and not pd.api.types.is_numeric_dtype(df[c])}
        aux = load_frame(spec["path"], spec.get("sheet"), spec.get("encoding"), aux_dtypes)
        aux.columns = [str(c).strip() for c in aux.columns]
        on = spec.get("on") or [cfg["id"], cfg["time"]]
        _cast_for_merge(df, aux, on, log["steps"])
        keep = spec.get("keep")
        missing = [c for c in on + (keep or []) if c not in aux.columns]
        if missing:
            raise KeyError(f"附表 {spec['path']} 缺少列: {missing}")
        if spec.get("drop_duplicates", True):
            before = len(aux)
            aux = aux.drop_duplicates(subset=on)
            if len(aux) < before:
                log["steps"].append({"step": "merge_dedup", "table": str(spec["path"]),
                                     "dropped": before - len(aux), "key": on})
        cols = list(dict.fromkeys(on + (keep or [c for c in aux.columns if c not in on])))
        before = len(df)
        df = df.merge(aux[cols], on=on, how=spec.get("how", "left"),
                      suffixes=("", "_aux"), indicator="_merge_flag")
        matched = int((df["_merge_flag"] == "both").sum())
        df = df.drop(columns=["_merge_flag"])
        log["steps"].append({
            "step": "merge", "table": str(spec["path"]), "key": on,
            "how": spec.get("how", "left"), "rows_before": before,
            "rows_after": int(len(df)), "matched": matched,
            "match_rate_pct": round(matched / before * 100, 2) if before else 0,
        })
        if before and matched / before < 0.5:
            log["warnings"].append(
                f"合并 {Path(spec['path']).name} 匹配率仅 {matched}/{before}，检查键类型与年份口径")

    for spec in cfg.get("derive") or []:
        before_cols = set(df.columns)
        df[spec["name"]] = df.eval(spec["expr"])
        log["steps"].append({"step": "derive", "name": spec["name"], "expr": spec["expr"],
                             "new": spec["name"] not in before_cols,
                             "missing": int(df[spec["name"]].isna().sum())})

    for spec in cfg.get("loo") or []:
        by = spec["by"]
        var = spec["var"]
        grouped = df.groupby(by, dropna=False)[var]
        total = grouped.transform("sum")
        count = grouped.transform("count")
        df[spec["name"]] = (total - df[var]) / (count - 1)
        log["steps"].append({"step": "leave_one_out", "name": spec["name"],
                             "var": var, "by": by,
                             "missing": int(df[spec["name"]].isna().sum())})

    for spec in cfg.get("filters") or []:
        before = len(df)
        df = df.query(spec["expr"]).copy()
        log["steps"].append({"step": "filter", "name": spec.get("name", spec["expr"]),
                             "expr": spec["expr"], "dropped": before - len(df)})

    for var, rule in (cfg.get("bounds") or {}).items():
        if var not in df.columns:
            log["warnings"].append(f"bounds 引用了不存在的变量 {var}")
            continue
        s = pd.to_numeric(df[var], errors="coerce")
        mask = pd.Series(False, index=df.index)
        if rule.get("min") is not None:
            mask |= s < rule["min"]
        if rule.get("max") is not None:
            mask |= s > rule["max"]
        n = int(mask.sum())
        if n:
            df.loc[mask, var] = pd.NA
        log["steps"].append({"step": "bound", "var": var, "min": rule.get("min"),
                             "max": rule.get("max"), "set_missing": n})

    win = cfg.get("winsorize") or {}
    lo_p, hi_p = win.get("lower", 1), win.get("upper", 99)
    for var in win.get("vars") or []:
        if var not in df.columns:
            log["warnings"].append(f"winsorize 引用了不存在的变量 {var}")
            continue
        s = pd.to_numeric(df[var], errors="coerce")
        if s.notna().sum() == 0:
            continue
        lo, hi = s.quantile(lo_p / 100), s.quantile(hi_p / 100)
        n_lo = int((s < lo).sum())
        n_hi = int((s > hi).sum())
        df[var] = s.clip(lo, hi)
        log["steps"].append({"step": "winsorize", "var": var, "lower": lo_p,
                             "upper": hi_p, "lo": round(float(lo), 8),
                             "hi": round(float(hi), 8),
                             "clipped_low": n_lo, "clipped_high": n_hi})

    for var, spec in (cfg.get("fill") or {}).items():
        if var not in df.columns:
            log["warnings"].append(f"fill 引用了不存在的变量 {var}")
            continue
        if not spec.get("reason"):
            raise ValueError(f"填充 {var} 必须写明 reason（学术诚信要求可追溯）")
        n = int(df[var].isna().sum())
        if n:
            df[var] = df[var].fillna(spec["value"])
        log["steps"].append({"step": "fill", "var": var, "value": spec["value"],
                             "filled": n, "reason": spec["reason"]})

    # ---- audits ----
    idv, tv = cfg.get("id"), cfg.get("time")
    panel = None
    if idv in df.columns and tv in df.columns:
        dup = int(df.duplicated(subset=[idv, tv]).sum())
        per_id = df.groupby(idv)[tv].nunique()
        years = df[tv].nunique()
        panel = {"id": idv, "time": tv, "n_ids": int(df[idv].nunique()),
                 "n_periods": int(years), "duplicate_keys": dup,
                 "balanced_ids": int((per_id == years).sum()),
                 "unbalanced_ids": int((per_id < years).sum())}
        if dup:
            log["warnings"].append(f"({idv}, {tv}) 仍有 {dup} 条重复，面板回归前必须处理")
    missing = {c: int(df[c].isna().sum()) for c in df.columns}
    log["rows_final"] = int(len(df))
    log["columns_final"] = [str(c) for c in df.columns]
    log["panel"] = panel
    log["missing"] = missing
    log["rows_dropped_total"] = int(log["rows_loaded"] - len(df))
    return df, log


def codebook(df, cfg, log):
    pd = _need_pandas()
    labels = cfg.get("labels") or {}
    lines = ["# 变量说明（codebook）", "",
             f"- 数据：`{cfg['output']}`",
             f"- 观测数：{len(df)}；变量数：{len(df.columns)}",
             f"- 生成时间：{log['generated_at']}", "",
             "| 变量 | 含义 | 类型 | 缺失 | 均值 | 最小 | 最大 |",
             "|---|---|---|---|---|---|---|"]
    for c in df.columns:
        s = df[c]
        if pd.api.types.is_numeric_dtype(s):
            lines.append(f"| {c} | {labels.get(c, '')} | {s.dtype} | {int(s.isna().sum())} | "
                         f"{s.mean():.4g} | {s.min():.4g} | {s.max():.4g} |")
        else:
            lines.append(f"| {c} | {labels.get(c, '')} | {s.dtype} | {int(s.isna().sum())} | - | - | - |")
    lines += ["", "## 样本筛选与流失", "",
              "| 步骤 | 规则 / 文件 | 删除 | 剩余 |", "|---|---|---|---|",
              f"| 初始 | 读入 `{Path(cfg['input']).name}` | - | {log['rows_loaded']} |"]
    remaining = log["rows_loaded"]
    for step in log["steps"]:
        if step["step"] == "merge":
            delta = step["rows_after"] - step["rows_before"]
            remaining = step["rows_after"]
            lines.append(
                f"| 合并 | {Path(step['table']).name}（匹配 {step['matched']}/{step['rows_before']}，"
                f"{step['match_rate_pct']}%） | {delta:+d} | {remaining} |")
        elif step["step"] == "filter":
            remaining -= step["dropped"]
            lines.append(
                f"| 筛选 | {step['name']}：`{step['expr']}` | -{step['dropped']} | {remaining} |")
    lines.append(f"| **最终** | — | -{log['rows_dropped_total']} | **{log['rows_final']}** |")
    lines += ["", "## 处理记录", ""]
    for step in log["steps"]:
        if step["step"] in ("winsorize", "bound", "merge", "fill", "filter", "leave_one_out"):
            lines.append(f"- {json.dumps(step, ensure_ascii=False)}")
    if log["warnings"]:
        lines += ["", "## 警告", ""] + [f"- {w}" for w in log["warnings"]]
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="配置驱动的面板清洗（带审计日志）")
    ap.add_argument("config", nargs="?", help="JSON 配置")
    ap.add_argument("--example", action="store_true", help="打印示例配置")
    ap.add_argument("--dry-run", action="store_true", help="只检查，不写文件")
    args = ap.parse_args(argv)
    if args.example:
        print(json.dumps(EXAMPLE, ensure_ascii=False, indent=2))
        return 0
    if not args.config:
        ap.print_help()
        return 2
    try:
        cfg = json.loads(Path(args.config).read_text(encoding="utf-8-sig"))
        if "input" not in cfg or "output" not in cfg:
            raise ValueError("配置必须包含 input 与 output")
        df, log = clean(cfg, args.dry_run)
    except (OSError, KeyError, ValueError) as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        return 2

    if not args.dry_run:
        write_frame(df, cfg["output"], cfg.get("labels"), log)
        out = Path(cfg["output"])
        out.with_suffix(".clean_log.json").write_text(
            json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8")
        out.with_suffix(".codebook.md").write_text(codebook(df, cfg, log), encoding="utf-8")

    print(f"数据: {log['rows_loaded']} 行 -> {log['rows_final']} 行（删 {log['rows_dropped_total']}）")
    for step in log["steps"]:
        if step["step"] == "merge":
            print(f"  合并 {Path(step['table']).name}: 匹配 {step['matched']}/{step['rows_before']} "
                  f"({step['match_rate_pct']}%)")
        elif step["step"] == "winsorize":
            print(f"  缩尾 {step['var']}: 下 {step['clipped_low']} / 上 {step['clipped_high']} 个观测")
        elif step["step"] == "bound":
            print(f"  边界 {step['var']}: {step['set_missing']} 个观测置缺失")
        elif step["step"] == "filter":
            print(f"  筛选 {step['name']}: 删除 {step['dropped']} 行")
    for w in log["warnings"]:
        print("  ! " + w)
    if args.dry_run:
        print("[dry-run] 未写文件")
    else:
        print(f"[OK] 已写 {cfg['output']}")
        print(f"     审计 {Path(cfg['output']).with_suffix('.clean_log.json')}")
        print(f"     说明 {Path(cfg['output']).with_suffix('.codebook.md')}")
    if (cfg.get("strict_duplicates") and (log.get("panel") or {}).get("duplicate_keys")):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
