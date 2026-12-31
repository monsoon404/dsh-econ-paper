#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate a complete, runnable Stata do-file from a JSON specification.

The generated file is deliberately explicit: data import, panel setup,
package checks, every model, a machine-readable ``results.csv`` exporter,
and esttab tables (RTF + CSV).  Edit the JSON, not the do-file, so the
analysis stays reproducible and reviewable.

Usage
-----
    python make_do.py spec.json                 # writes spec.outdir/analysis.do
    python make_do.py spec.json --stdout        # print only
    python make_do.py spec.json --do-file run.do
    python make_do.py --example > spec.example.json

Then run it with::

    python stata_run.py "C:/project/03_code/analysis.do"

Spec (minimum)::

    {
      "data": {"path": "C:/project/02_data/clean/panel.csv", "type": "csv"},
      "id": "stkcd", "time": "year",
      "controls": ["Size", "Lev", "ROA"],
      "cluster": "stkcd",
      "outdir": "C:/project/04_output",
      "models": [
        {"name": "M1", "label": "基准", "cmd": "reghdfe",
         "y": "tfp", "x": ["service_ratio"],
         "absorb": ["stkcd", "year"], "cluster": "stkcd"}
      ],
      "table": {"file": "表5-2_基准回归.rtf"}
    }

Supported ``cmd``: reghdfe, ivreghdfe, ivreg2, reg, areg, xtreg.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

EXAMPLE = {
    "project": "示例：服务型制造与企业 TFP",
    "data": {"path": "C:/project/02_data/clean/panel.csv", "type": "csv"},
    "id": "stkcd",
    "time": "year",
    "controls": ["Size", "Lev", "ROA", "Growth"],
    "cluster": "stkcd",
    "outdir": "C:/project/04_output",
    "do_file": "C:/project/03_code/analysis.do",
    "pre": [
        "* 可选：在建模前派生变量或限定样本",
        "capture confirm variable ln_size",
        "if _rc gen ln_size = ln(Size)",
    ],
    "models": [
        {"name": "M1", "label": "(1) 无控制", "cmd": "reghdfe",
         "y": "tfp", "x": ["service_ratio"], "controls": [],
         "absorb": ["stkcd", "year"], "cluster": "stkcd"},
        {"name": "M2", "label": "(2) 加控制", "cmd": "reghdfe",
         "y": "tfp", "x": ["service_ratio"],
         "absorb": ["stkcd", "year"], "cluster": "stkcd"},
        {"name": "IV1", "label": "(3) 工具变量", "cmd": "ivreghdfe",
         "y": "tfp", "x": [], "endog": ["service_ratio"], "iv": ["IV_serv"],
         "absorb": ["year"], "cluster": "stkcd"},
    ],
    "table": {
        "file": "表5-2_基准回归.rtf",
        "keep": ["service_ratio"],
        "stats": ["N", "r2_a"],
        "notes": "括号内为企业层面聚类稳健标准误；*** p<0.01, ** p<0.05, * p<0.1。",
    },
}


def _q(s: str) -> str:
    """Quote a Windows/POSIX path for Stata (double quotes; no shell involved)."""
    return '"' + str(s).replace('"', '""') + '"'


def _join(items) -> str:
    return " ".join(str(x) for x in (items or []) if str(x).strip())


def _categorical_vars(spec: dict) -> list:
    """需要在 do 开头做“字符串则 encode”的变量：面板 id、聚类、吸收变量。"""
    seen, out = set(), []
    def add(v):
        v = str(v).strip() if v else ""
        if v and v not in seen:
            seen.add(v); out.append(v)
    add(spec.get("id"))
    add(spec.get("time"))
    add(spec.get("cluster"))
    for m in spec.get("models") or []:
        add(m.get("cluster"))
        for a in (m.get("absorb") or []):
            add(a)
    return out


def _ref(v: str, cat) -> str:
    """分类变量统一通过 $V_<var> 引用：数值原样、字符串已 encode 成 <var>_n。"""
    v = str(v).strip()
    return f"$V_{v}" if v in (cat or ()) else v


def _model_command(m: dict, spec: dict, index: int, cat=None) -> str:
    cmd = (m.get("cmd") or "reghdfe").lower()
    y = m.get("y") or spec.get("y")
    if not y:
        raise ValueError(f"模型 {index} 缺少 y")
    xs = m.get("x") or []
    controls = m.get("controls")
    if controls is None:
        controls = spec.get("controls", [])
    rhs = _join(list(xs) + list(controls))
    cluster = m.get("cluster") or spec.get("cluster") or ""
    absorb = _join(_ref(a, cat) for a in (m.get("absorb") or []))
    condition = (m.get("if") or "").strip()
    cond = f" if {condition}" if condition else ""
    extra = (m.get("options") or "").strip()
    extra = (" " + extra) if extra else ""

    cluster_ref = _ref(cluster, cat) if cluster else ""
    if cmd == "reghdfe":
        if not absorb:
            raise ValueError(f"模型 {index} 的 reghdfe 需要 absorb")
        vce = f" vce(cluster {cluster_ref})" if cluster else " vce(robust)"
        return (f"reghdfe {y} {rhs}{cond}, absorb({absorb}){vce}{extra}").strip()
    if cmd == "ivreghdfe":
        endog = _join(m.get("endog") or xs)
        iv = _join(m.get("iv") or [])
        if not endog or not iv:
            raise ValueError(f"模型 {index} 的 ivreghdfe 需要 endog 与 iv")
        vce = f" vce(cluster {cluster_ref})" if cluster else ""
        ab = f" absorb({absorb})" if absorb else ""
        return f"ivreghdfe {y} {rhs} ({endog} = {iv}){cond}, {ab}{vce}{extra}".replace(" ,", ",").strip()
    if cmd == "ivreg2":
        endog = _join(m.get("endog") or xs)
        iv = _join(m.get("iv") or [])
        if not endog or not iv:
            raise ValueError(f"模型 {index} 的 ivreg2 需要 endog 与 iv")
        opts = "robust"
        if cluster:
            opts += f" cluster({cluster_ref})"
        return f"ivreg2 {y} {rhs} ({endog} = {iv}){cond}, {opts}{extra}".strip()
    if cmd == "reg":
        opts = f"cluster({cluster_ref})" if cluster else "robust"
        return f"reg {y} {rhs}{cond}, {opts}{extra}".strip()
    if cmd == "areg":
        if not absorb:
            raise ValueError(f"模型 {index} 的 areg 需要 absorb")
        opts = f"absorb({absorb})"
        if cluster:
            opts += f" cluster({cluster_ref})"
        return f"areg {y} {rhs}{cond}, {opts}{extra}".strip()
    if cmd == "xtreg":
        opts = "fe"
        if cluster:
            opts += f" cluster({cluster_ref})"
        return f"xtreg {y} {rhs}{cond}, {opts}{extra}".strip()
    raise ValueError(f"模型 {index} 使用了不支持的 cmd: {cmd}")


def _import_block(data: dict) -> list[str]:
    path = data.get("path") or data.get("file")
    if not path:
        raise ValueError("data.path 不能为空")
    kind = (data.get("type") or Path(path).suffix.lstrip(".")).lower()
    if kind in ("xlsx", "xls", "excel"):
        sheet = data.get("sheet")
        opts = f' sheet({_q(sheet)})' if sheet else ""
        return [f"import excel using {_q(path)}, firstrow clear{opts}"]
    if kind in ("csv", "txt", "tsv", "delimited"):
        enc = data.get("encoding", "utf-8")
        # import delimited lowercases names by default; that silently breaks
        # specs written with Size/Lev/ROA.  case(preserve) keeps them as-is.
        case = data.get("case", "preserve")
        return [f'import delimited using {_q(path)}, varnames(1) encoding("{enc}") case({case}) clear']
    if kind in ("dta", "stata"):
        return [f"use {_q(path)}, clear"]
    raise ValueError(f"无法识别的 data.type: {kind}")


def _table_block(spec: dict, models: list[dict]) -> list[str]:
    table = spec.get("table") or {}
    if not table or table.get("enabled", True) is False:
        return []
    outdir = spec["outdir"]
    fname = table.get("file") or "regression_table.rtf"
    names = [m["name"] for m in models]
    keep = table.get("keep")
    if keep is None:
        keep = []
        for m in models:
            keep += list(m.get("x") or [])
            keep += list(m.get("endog") or [])
        # de-duplicate, preserve order
        seen = set()
        keep = [v for v in keep if not (v in seen or seen.add(v))]
    labels = table.get("mtitles") or [m.get("label") or m["name"] for m in models]
    stats = table.get("stats") or ["N", "r2_a"]
    stat_labels = {"N": "N", "r2": "R²", "r2_a": "调整R²", "F": "F",
                   "widstat": "KP-Wald F", "cdf": "CD F", "j": "Hansen J",
                   "jp": "Hansen p", "idstat": "KP-rk LM", "idp": "KP p"}
    fmt = []
    for s in stats:
        fmt.append("%9.0f" if s == "N" else "%9.4f")
    stats_opt = "stats(" + " ".join(stats) + ", fmt(" + " ".join(fmt) + ") labels(" + \
        " ".join(f'"{stat_labels.get(s, s)}"' for s in stats) + "))"
    common = [
        f'b(%9.4f) se(%9.4f) star(* 0.1 ** 0.05 *** 0.01)',
        stats_opt,
        "mtitles(" + " ".join(f'"{x}"' for x in labels) + ")",
    ]
    if keep:
        common.insert(0, "keep(" + " ".join(keep) + ")")
    notes = table.get("notes")
    if notes:
        common.append("addnotes(" + json.dumps(notes, ensure_ascii=False) + ")")
    if table.get("label", True):
        common.append("label")
    rtf = " ".join(common)
    csv = " ".join(c for c in common if not c.startswith("addnotes")) + " csv"
    return [
        "* ---- esttab 导出：论文表（RTF 三线表 + CSV 机器可读）----",
        f'esttab {" ".join(names)} using {_q(str(Path(outdir) / fname))}, replace {rtf}',
        f'esttab {" ".join(names)} using {_q(str(Path(outdir) / (Path(fname).stem + ".csv")))}, replace {csv}',
    ]


EXPORTER = r"""
* ============================================================================
* 机器可读结果导出器：把每个模型的系数、标准误、p 值与关键统计量写入
* results.csv。论文数值核验以这个文件（以及 Stata 日志）为唯一事实来源。
* ============================================================================
capture program drop _econ_export_results
program define _econ_export_results
    version 16
    args model outdir
    local f "`outdir'/results.csv"
    capture confirm file "`f'"
    local newfile = (_rc != 0)
    capture file close _econrf
    file open _econrf using "`f'", write append text
    if `newfile' {
        file write _econrf ("model,term,stat,value" + char(10))
    }
    local terms : colnames e(b)
    foreach t of local terms {
        local tt = subinstr("`t'", ",", ";", .)
        local bb = _b[`t']
        local ss = _se[`t']
        if !missing(`bb') {
            file write _econrf ("`model',`tt',b," + strtrim(string(`bb', "%24.12g")) + char(10))
        }
        if !missing(`ss') {
            file write _econrf ("`model',`tt',se," + strtrim(string(`ss', "%24.12g")) + char(10))
        }
        if !missing(`bb') & !missing(`ss') & `ss' > 0 {
            local tt2 = `bb'/`ss'
            local pp = 2*(1-normal(abs(`tt2')))
            file write _econrf ("`model',`tt',t," + strtrim(string(`tt2', "%24.12g")) + char(10))
            file write _econrf ("`model',`tt',p," + strtrim(string(`pp', "%24.12g")) + char(10))
        }
    }
    foreach s in N r2 r2_a F df_r widstat cdf j jp idstat idp {
        local vv = .
        capture local vv = e(`s')
        if _rc == 0 & !missing(`vv') {
            file write _econrf ("`model',_`s',value," + strtrim(string(`vv', "%24.12g")) + char(10))
        }
    }
    capture file close _econrf
end
""".strip("\n").splitlines()


def build(spec: dict) -> str:
    if not spec.get("models"):
        raise ValueError("spec.models 不能为空")
    outdir = spec.get("outdir")
    if not outdir:
        raise ValueError("spec.outdir 不能为空")
    lines: list[str] = []
    proj = spec.get("project") or "未命名项目"
    lines += [
        "* ============================================================================",
        f"* 由 make_do.py 自动生成：{proj}",
        "* 修改请改 JSON spec 后重新生成，不要直接手改本文件（保证可复现）。",
        "* ============================================================================",
        "",
        "clear all",
        "set more off",
        "set linesize 200",
        "capture log close",
        "version 16",
        "",
        f"local outdir {_q(outdir)}",
        'capture mkdir "`outdir\'"',
        '* 每次运行重建机器可读结果，避免旧结果被 append 造成重复行',
        'capture erase "`outdir\'/results.csv"',
        "",
        "* ---- 依赖：缺失才安装（需要网络；离线环境预先装好即可）----",
        "foreach pkg in reghdfe ftools estout ivreg2 ivreghdfe {",
        "    capture which `pkg'",
        "    if _rc ssc install `pkg', replace",
        "}",
        "",
        "* ---- 导入数据 ----",
    ]
    lines += _import_block(spec.get("data") or {})
    lines += [""]
    cat = _categorical_vars(spec)
    if cat:
        lines += [
            "* ---- 字符串 id/cluster/absorb 变量自动 encode ----",
            "* xtset 与 reghdfe 的 absorb()/cluster() 不接受字符串变量（r(109)）；",
            "* 若变量本身是数值（含导入时被转成数值的代码），则原样使用。",
            f"foreach v in {' '.join(cat)} {{",
            "    capture confirm string variable `v'",
            "    if _rc == 0 {",
            "        capture drop `v'_n",
            "        encode `v', gen(`v'_n)",
            "        global V_`v' `v'_n",
            "    }",
            "    else {",
            "        global V_`v' `v'",
            "    }",
            "}",
            "",
        ]
    if spec.get("id") and spec.get("time"):
        id_ref = _ref(spec["id"], cat)
        time_ref = _ref(spec["time"], cat)
        lines += [
            f"* ---- 面板设定 ----",
            f"xtset {id_ref} {time_ref}",
            "capture xtdescribe",
            "",
        ]
    pre = spec.get("pre") or []
    if pre:
        lines.append("* ---- 用户前置步骤 ----")
        lines += [str(x) for x in pre]
        lines.append("")
    lines += EXPORTER
    lines += [""]
    lines.append("* ---- 模型 ----")
    lines.append("eststo clear")
    for i, m in enumerate(spec["models"], 1):
        name = m.get("name") or f"M{i}"
        if not name.replace("_", "").isalnum():
            raise ValueError(f"模型名必须是字母数字下划线: {name}")
        label = m.get("label") or name
        command = _model_command(m, spec, i, cat)
        lines.append(f"* {label}")
        lines.append(f"eststo {name}: {command}")
        lines.append(f'_econ_export_results "{name}" "`outdir\'"')
        lines.append("")
    lines += _table_block(spec, spec["models"])
    lines += [
        "",
        '* ---- 完成标记（stata_run.py 也识别 end of do-file）----',
        'di "ECON_DONE"',
        "",
    ]
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="从 JSON spec 生成完整 Stata do 文件")
    ap.add_argument("spec", nargs="?", help="spec JSON 路径")
    ap.add_argument("--stdout", action="store_true", help="只打印，不写文件")
    ap.add_argument("--do-file", help="覆盖 spec 中的 do_file")
    ap.add_argument("--example", action="store_true", help="打印示例 spec")
    args = ap.parse_args(argv)
    if args.example:
        print(json.dumps(EXAMPLE, ensure_ascii=False, indent=2))
        return 0
    if not args.spec:
        ap.print_help()
        return 2
    try:
        spec = json.loads(Path(args.spec).read_text(encoding="utf-8-sig"))
        text = build(spec)
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        return 2
    if args.stdout:
        print(text)
        return 0
    out = args.do_file or spec.get("do_file") or str(Path(spec["outdir"]) / "analysis.do")
    path = Path(out)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    print(f"[OK] 已生成 {path}（{len(text.splitlines())} 行，{len(spec['models'])} 个模型）")
    print(f"下一步: python stata_run.py {_q(str(path))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
