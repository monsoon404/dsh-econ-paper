#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Verify every number in the paper against the regression facts.

Ground truth is ``results.csv`` written by the generated do-file (and
optionally the parsed RTF table).  Two mechanisms catch different mistakes:

1. **Placeholders** ``{{M1.service_ratio.b}}`` are rendered from facts, so the
   paper cannot drift when a regression is re-run.  Unresolved placeholders are
   hard errors.
2. **Near-miss scan** flags prose numbers that are *close to* a fact but not
   equal at the stated precision — the classic 102.872 vs 102.709 transcription
   error.  It reports for review, not proof of error.

Usage
-----
    python verify_numbers.py paper.md --facts results.csv
    python verify_numbers.py paper.md --facts results.csv --table tables.json --check
    python verify_numbers.py paper.md --facts results.csv --render paper_rendered.md

Placeholder forms (``stat`` defaults to ``b``)::

    {{M1.service_ratio.b}}   {{M1.service_ratio.se}}   {{M1.service_ratio.p}}
    {{M1.N}}                 {{M1.r2_a}}                {{M1.F}}
    {{M1.b:6}}               # six decimals

Exit codes: 0 clean, 1 hard error, 2 usage.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

PLACEHOLDER = re.compile(
    r"(`?)\{\{\s*([A-Za-z0-9_]+(?:\.[A-Za-z0-9_*\-]+){1,2})(?::(\d+))?\s*\}\}\1")
NUM = re.compile(r"(?<![0-9A-Za-z_.\-])(-?\d{1,3}(?:,\d{3})+(?:\.\d+)?|-?\d+(?:\.\d+)?)(?![0-9A-Za-z_])")
YEAR = re.compile(r"^(19|20)\d{2}$")
CITATION = re.compile(r"\[\d+(?:[-,]\d+)*\]")
STAT_INT = {"N"}
STAT_ROWS = {
    "n": "_N", "样本量": "_N", "观测值": "_N", "observations": "_N",
    "r2": "_r2", "r²": "_r2", "r-squared": "_r2",
    "调整r2": "_r2_a", "调整r²": "_r2_a", "adj r2": "_r2_a",
    "adj. r2": "_r2_a", "adjusted r2": "_r2_a", "调整后的r2": "_r2_a",
    "f": "_F", "f统计量": "_F",
}


def read_csv_facts(path: Path):
    facts, models, terms = {}, [], {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            try:
                value = float(row["value"])
            except (KeyError, TypeError, ValueError):
                continue
            model, term, stat = row["model"], row["term"], row["stat"]
            facts[(model, term, stat)] = value
            if model not in models:
                models.append(model)
                terms[model] = []
            if stat == "b" and term not in terms.get(model, []):
                terms[model].append(term)
    return facts, models, terms


def read_table(path: Path):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if isinstance(data, dict):
        data = [data]
    return data


def fmt(value, decimals=None, stat="b"):
    if value is None:
        return ""
    if stat in STAT_INT:
        return f"{value:,.0f}"
    d = 4 if decimals is None else int(decimals)
    return f"{value:.{d}f}"


def resolve(key: str, facts: dict, models: list[str], terms: dict):
    parts = key.split(".")
    model = parts[0]
    if model not in terms:
        return None
    if len(parts) == 2:
        stat = parts[1]
        if stat in ("N", "r2", "r2_a", "F", "widstat", "cdf", "j", "jp", "idstat", "idp"):
            return facts.get((model, f"_{stat}", "value"))
        if stat in ("b", "se", "t", "p"):
            meaningful = [t for t in terms[model] if t != "_cons"]
            if len(meaningful) != 1:
                return None
            return facts.get((model, meaningful[0], stat))
        return None
    if len(parts) == 3:
        return facts.get((model, parts[1], parts[2]))
    return None


def extract_text(path: Path) -> str:
    if path.suffix.lower() == ".docx":
        try:
            from docx import Document
        except ImportError:
            raise SystemExit("[FAIL] 读取 docx 需要 python-docx")
        doc = Document(path)
        chunks = [p.text for p in doc.paragraphs]
        for table in doc.tables:
            for row in table.rows:
                chunks.append(" | ".join(c.text for c in row.cells))
        return "\n".join(chunks)
    return path.read_text(encoding="utf-8-sig")


def scan_numbers(text: str):
    """Yield (line_no, value, context) for prose numbers, skipping citations/years."""
    for no, line in enumerate(text.splitlines(), 1):
        if line.strip().startswith("|"):
            continue
        cleaned = CITATION.sub(" ", line)
        cleaned = re.sub(r"表\s*\d+(?:[-.]\d+)?", " ", cleaned)
        cleaned = re.sub(r"图\s*\d+(?:[-.]\d+)?", " ", cleaned)
        for m in NUM.finditer(cleaned):
            raw = m.group(1)
            if YEAR.match(raw):
                continue
            try:
                val = float(raw.replace(",", ""))
            except ValueError:
                continue
            yield no, val, line.strip()[:120]


def near_miss(text, facts, rel_tol=0.05):
    by_value = []
    for (model, term, stat), value in facts.items():
        if stat in ("b", "se", "t", "p", "r2", "r2_a", "F", "widstat", "cdf"):
            by_value.append((model, term, stat, value))
    findings = []
    for line_no, val, context in scan_numbers(text):
        exact = False
        for model, term, stat, fv in by_value:
            if fv == 0:
                if val == 0:
                    exact = True
                    break
                continue
            if abs(val - fv) <= 0.5 * 10 ** -4:
                exact = True
                break
        if exact:
            continue
        best = None
        for model, term, stat, fv in by_value:
            if fv == 0 or val == 0:
                continue
            rel = abs(val - fv) / max(abs(fv), 1e-12)
            if rel <= rel_tol:
                if best is None or rel < best[0]:
                    best = (rel, model, term, stat, fv)
        if best:
            findings.append({
                "line": line_no, "text_value": val, "fact_value": best[4],
                "model": best[1], "term": best[2], "stat": best[3],
                "relative_diff_pct": round(best[0] * 100, 3), "context": context,
            })
    return findings


def check_table(tables, facts, models, terms, tol=0.5 * 10 ** -4,
                strict_columns=False):
    """Compare parsed esttab tables against results.csv.

    A table may declare explicit ``columns`` (list or {column_index: model})
    in tables.json to override the global model order.  A value that exists in
    another model but not in the mapped column is reported as a likely column
    mismatch instead of silently passing; with ``strict_columns`` it is a hard
    error.
    """
    problems, column_mismatches = [], []

    def mismatch(entry, global_ok):
        if global_ok:
            column_mismatches.append(entry)
            if strict_columns:
                problems.append(entry)
        else:
            problems.append(entry)

    for table in tables:
        rows = table.get("rows") or []
        declared = table.get("columns") or table.get("model_map") or {}
        for row_idx, row in enumerate(rows):
            if not row or row_idx == 0:
                continue  # first row is the header
            label = row[0].strip()
            if not label or label.startswith("(") or label.startswith("（"):
                continue  # header row or empty label
            if label.lower() in ("变量", "variable", "模型", "model", "变量名称"):
                continue
            stat_row = STAT_ROWS.get(label.lower().replace(" ", ""))
            for col, cell in enumerate(row[1:], 1):
                raw = cell.replace("*", "").strip()
                if not raw or raw in ("-", "—", ""):
                    continue
                is_se = raw.startswith("(") and raw.endswith(")") or raw.startswith("（")
                raw = raw.strip("()（）")
                try:
                    val = float(raw.replace(",", ""))
                except ValueError:
                    continue
                if isinstance(declared, list):
                    model = declared[col - 1] if col - 1 < len(declared) else None
                else:
                    model = declared.get(str(col), declared.get(col))
                if model is None:
                    model = models[col - 1] if col - 1 < len(models) else None
                entry = {"table": table.get("file", ""), "row": label,
                         "column": col, "cell": cell, "value": val,
                         "stat": stat_row or ("se" if is_se else "b"), "model": model}
                within = lambda c: c is not None and abs(c - val) <= max(tol, abs(val) * 1e-5)
                if stat_row:
                    candidates = [facts.get((model, stat_row, "value"))] if model else []
                    if not any(within(c) for c in candidates):
                        global_ok = any(
                            within(v) for (m, t, s), v in facts.items() if t == stat_row)
                        mismatch(entry, global_ok)
                    continue
                stat = "se" if is_se else "b"
                candidates = [facts.get((model, label, stat))] if model else []
                if not any(within(c) for c in candidates):
                    global_ok = any(within(v) for (m, t, s), v in facts.items()
                                    if s == stat and t == label)
                    mismatch(entry, global_ok)
    return problems, column_mismatches


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="正文 = 表格 = 回归结果 三方数值核验")
    ap.add_argument("paper", help="Markdown 或 docx 论文")
    ap.add_argument("--facts", required=True, help="results.csv（make_do.py 生成）")
    ap.add_argument("--table", help="parse_rtf.py --json-out 生成的表格 JSON")
    ap.add_argument("--render", help="把占位符替换为数字后另存 Markdown")
    ap.add_argument("--report", help="核验报告 Markdown")
    ap.add_argument("--rel-tol", type=float, default=0.05, help="近似数字判定阈值（默认 5%%）")
    ap.add_argument("--check", action="store_true", help="严格模式：近似数字也算失败")
    ap.add_argument("--strict-columns", action="store_true",
                    help="严格列映射：表格数值出现在其他模型而非映射列时算硬错误")
    args = ap.parse_args(argv)

    paper_path = Path(args.paper)
    facts_path = Path(args.facts)
    if not paper_path.is_file() or not facts_path.is_file():
        print("[FAIL] 论文或 facts 文件不存在", file=sys.stderr)
        return 2
    facts, models, terms = read_csv_facts(facts_path)
    if not facts:
        print("[FAIL] results.csv 为空或格式不对（需要 model,term,stat,value）", file=sys.stderr)
        return 2
    text = extract_text(paper_path)

    # ---- placeholders ----
    placeholders, unresolved = [], []
    for m in PLACEHOLDER.finditer(text):
        key, decimals = m.group(2), m.group(3)
        full = m.group(0)
        value = resolve(key, facts, models, terms)
        if value is None:
            unresolved.append({"placeholder": full, "key": key})
            continue
        stat = key.split(".")[-1]
        rendered = fmt(value, decimals, "N" if stat in STAT_INT else stat)
        placeholders.append({"placeholder": full, "key": key, "value": rendered})

    rendered_text = text
    for item in sorted(placeholders, key=lambda x: -len(x["placeholder"])):
        rendered_text = rendered_text.replace(item["placeholder"], item["value"])

    # ---- near-miss scan (only on prose with placeholders already substituted) ----
    near = near_miss(rendered_text, facts, args.rel_tol)

    # ---- table check ----
    table_problems, column_mismatches = [], []
    if args.table:
        table_problems, column_mismatches = check_table(
            read_table(Path(args.table)), facts, models, terms,
            strict_columns=args.strict_columns)

    hard = []
    if unresolved:
        hard.append(f"{len(unresolved)} 个占位符无法解析（模型/变量/统计量名不存在）")
    if table_problems:
        hard.append(f"{len(table_problems)} 个表格数字在 results.csv 中找不到对应值")
    if any("nan" in str(v).lower() or "inf" in str(v).lower() for v in facts.values()):
        hard.append("results.csv 中存在 NaN/Inf，回归可能未正常收敛")

    # ---- report ----
    lines = ["# 数值核验报告", "",
             f"- 论文：`{paper_path}`",
             f"- 事实来源：`{facts_path}`（{len(facts)} 个数值，{len(models)} 个模型）",
             f"- 占位符：{len(placeholders) + len(unresolved)} 个，可解析 {len(placeholders)}",
             f"- 近似数字线索：{len(near)} 条",
             f"- 表格异常：{len(table_problems)} 处",
             f"- 疑似列对应错误：{len(column_mismatches)} 处", ""]
    if unresolved:
        lines += ["## 硬错误：无法解析的占位符", ""]
        for item in unresolved:
            lines.append(f"- `{item['placeholder']}`（模型或变量不存在）")
        lines.append("")
    if table_problems:
        lines += ["## 硬错误：表格数字与结果文件不一致", "",
                  "| 表 | 行 | 列 | 单元格 | 模型 | 类型 |", "|---|---|---|---|---|---|"]
        for p in table_problems:
            lines.append(f"| {p['table']} | {p['row']} | {p['column']} | {p['cell']} | "
                         f"{p['model'] or '-'} | {p['stat']} |")
        lines.append("")
    if column_mismatches:
        lines += ["## 需人工复核：疑似列对应错误（数值属于其他模型）", "",
                  "| 表 | 行 | 列 | 单元格 | 映射模型 | 类型 |", "|---|---|---|---|---|---|"]
        for p in column_mismatches[:60]:
            lines.append(f"| {p['table']} | {p['row']} | {p['column']} | {p['cell']} | "
                         f"{p['model'] or '-'} | {p['stat']} |")
        lines.append("")
    if near:
        lines += ["## 需人工复核：疑似誊写误差", "",
                  "| 行 | 正文数字 | 事实值 | 差异 | 出处 | 上下文 |",
                  "|---|---|---|---|---|---|"]
        for n in near[:60]:
            lines.append(f"| {n['line']} | {n['text_value']} | {n['fact_value']:.6g} | "
                         f"{n['relative_diff_pct']}% | {n['model']}.{n['term']}.{n['stat']} | "
                         f"{n['context'][:60]} |")
        lines.append("")
    if placeholders:
        lines += ["## 占位符渲染", ""]
        for item in placeholders[:80]:
            lines.append(f"- `{item['placeholder']}` -> {item['value']}")
        lines.append("")
    if not (unresolved or table_problems or near or column_mismatches):
        lines += ["## 结论", "", "所有占位符可解析，正文与表格数字均能在结果文件中找到。", ""]
    report = "\n".join(lines) + "\n"

    if args.report:
        Path(args.report).write_text(report, encoding="utf-8")
    if args.render:
        Path(args.render).write_text(rendered_text, encoding="utf-8")

    print(f"占位符 {len(placeholders)}/{len(placeholders) + len(unresolved)} 可解析")
    print(f"近似数字线索 {len(near)} 条；表格异常 {len(table_problems)} 处；"
          f"疑似列对应错误 {len(column_mismatches)} 处")
    for msg in hard:
        print("  [X] " + msg)
    if near:
        print("  [!] 有近似数字，需人工核对（见报告）")
    if args.report:
        print(f"报告: {args.report}")
    if args.render:
        print(f"渲染稿: {args.render}")
    if hard:
        return 1
    if args.check and near:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
