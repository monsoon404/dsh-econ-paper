#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Create the standard folder layout for an empirical economics paper.

The layout is deliberately boring and explicit so that every later step has a
predictable home and the final replication package is assembled by copying
folders, not by hunting for files.

Usage
-----
    python scaffold_project.py "D:/thesis"
    python scaffold_project.py "D:/thesis" --title "服务型制造与企业 TFP" --author "张三"
    python scaffold_project.py "D:/thesis" --template "D:/学校模板.docx"

Exit codes: 0 created, 2 target exists without --force.
"""
from __future__ import annotations

import argparse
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

DIRS = [
    "00_admin", "01_literature/pdf", "01_literature/notes",
    "02_data/raw", "02_data/clean", "03_code", "03_code/ado",
    "04_output/tables", "04_output/figures", "05_paper", "06_repro",
]

README = """# {title}

> 实证经济学论文项目。目录与流程由 econ-research 技能生成。

## 目录

| 目录 | 放什么 | 规则 |
|---|---|---|
| `00_admin/` | 任务书、学校模板、数据许可、伦理材料 | 原始文件只读 |
| `01_literature/` | `refs.json`、`references.bib`、PDF、阅读笔记 | 文献题录必须可溯源 |
| `02_data/raw/` | 原始导出（CSMAR/Wind/统计局/问卷） | **永不修改** |
| `02_data/clean/` | 清洗后面板 + `*.clean_log.json` + codebook | 由脚本生成 |
| `03_code/` | `master.do`、清洗/回归 do、日志 | 只改代码，不改结果 |
| `04_output/` | 回归表（RTF/CSV）、图 | 由代码生成 |
| `05_paper/` | `paper.md`（唯一源）、生成的 docx | 不改 docx |
| `06_repro/` | 复现说明、环境快照、提交包 | 交付前整理 |

## 流程

1. **文献**：`econ-literature` → `01_literature/refs.json`
2. **数据**：`econ-data` → `02_data/clean/panel_clean.csv` + 审计日志
3. **回归**：`econ-stata` → `03_code/analysis.do` → `04_output/`
4. **成稿**：`econ-paper` → `05_paper/paper.docx` + 数值核验报告
5. **交付**：`06_repro/README.md` + 代码 + 清洗日志

## 三条红线

- 不编造文献；题录不确定就标“待核实”。
- 数值只认 `results.csv` / Stata 日志原文。
- 缺失值不随意填 0；缩尾在所有 merge 之后。

## 当前状态

- [ ] 研究问题与识别策略确定
- [ ] 文献综述与参考文献表
- [ ] 数据清洗与描述统计
- [ ] 基准回归
- [ ] 稳健性/机制/异质性/内生性
- [ ] 正文与表格数值核验
- [ ] 按学校模板排版
"""

MASTER = """* ============================================================================
* master.do —— 全流程入口（在项目根目录用 Stata 批处理运行）
* 由 econ-research 技能生成；先改下面的路径，再按步骤取消注释。
* ============================================================================
clear all
set more off
set linesize 200
capture log close

global root "{root}"
global raw  "$root/02_data/raw"
global clean "$root/02_data/clean"
global code "$root/03_code"
global out  "$root/04_output"

* ---- 0. 环境 ----
do "$code/00_setup.do"

* ---- 1. 清洗：生成 $clean/panel_clean.csv + 审计日志 ----
* do "$code/01_clean.do"

* ---- 2. 回归：生成 results.csv + 表 ----
* do "$code/02_regression.do"

* ---- 3. 描述统计与图 ----
* do "$code/03_describe.do"

di "MASTER_DONE"
"""

SETUP = """* 00_setup.do —— 包与路径检查
foreach pkg in reghdfe ftools estout ivreg2 ivreghdfe winsor2 {
    capture which `pkg'
    if _rc ssc install `pkg', replace
}
set scheme s2color
graph set window fontface "SimSun"
"""

OUTLINE = """# {title}

## 摘要

（300–800 字：问题、数据、方法、核心结果、贡献。数字用占位符 `{{{{M1.service_ratio.b}}}}`，最后统一渲染。）

**关键词**：关键词1；关键词2；关键词3

## Abstract

（与中文摘要对应；英文 150–250 words。）

**Keywords**: keyword1; keyword2; keyword3

## 一、引言

### （一）研究背景与问题

### （二）研究思路与方法

### （三）边际贡献

## 二、文献综述

### （一）核心概念界定

### （二）测度方法

### （三）相关经验研究

### （四）述评与本文定位

## 三、理论分析与研究假设

## 四、研究设计

### （一）样本与数据来源

### （二）变量定义

### （三）模型设定

## 五、实证结果

### （一）描述性统计

### （二）基准回归

### （三）稳健性检验

### （四）机制检验

### （五）异质性分析

### （六）内生性处理

## 六、结论与政策建议

## 参考文献

## 附录
"""

DATA_README = """# 数据目录规则

- `raw/`：原始导出文件，**只读**。文件名保留导出日期与来源，例如
  `csmar_2026-12-05_上市公司财务.xlsx`。
- `clean/`：只由 `clean_panel.py` 生成，包含：
  - `panel_clean.csv`：清洗后面板；
  - `panel_clean.clean_log.json`：每一步的行数、缩尾计数、merge 匹配率；
  - `panel_clean.codebook.md`：变量说明。
- 不把中间文件散落在根目录；不在 Excel 里手工改数后覆盖 raw。
"""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="创建实证论文项目目录与模板")
    ap.add_argument("target")
    ap.add_argument("--title", default="未命名实证论文")
    ap.add_argument("--author", default="")
    ap.add_argument("--institution", default="")
    ap.add_argument("--template", help="复制学校 Word 模板到 00_admin/")
    ap.add_argument("--force", action="store_true", help="目标目录非空时仍然写入缺失文件")
    args = ap.parse_args(argv)

    root = Path(args.target).expanduser().resolve()
    if root.exists() and any(root.iterdir()) and not args.force:
        print(f"[FAIL] 目录非空: {root}\n  加 --force 只补齐缺失文件，不覆盖已有内容。",
              file=sys.stderr)
        return 2
    for d in DIRS:
        (root / d).mkdir(parents=True, exist_ok=True)

    def write_if_missing(rel, content):
        path = root / rel
        if path.exists():
            return False
        path.write_text(content, encoding="utf-8")
        return True

    created = []
    manifest = {
        "schema": "econ-project/1",
        "title": args.title,
        "author": args.author,
        "institution": args.institution,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "paths": {d: d for d in DIRS},
        "status": {"literature": "pending", "data": "pending",
                   "regression": "pending", "paper": "pending"},
    }
    if write_if_missing("project.json",
                        json.dumps(manifest, ensure_ascii=False, indent=2)):
        created.append("project.json")
    if write_if_missing("README.md", README.format(title=args.title)):
        created.append("README.md")
    if write_if_missing("03_code/master.do", MASTER.format(root=str(root).replace("\\", "/"))):
        created.append("03_code/master.do")
    if write_if_missing("03_code/00_setup.do", SETUP):
        created.append("03_code/00_setup.do")
    if write_if_missing("05_paper/outline.md", OUTLINE.format(title=args.title)):
        created.append("05_paper/outline.md")
    if write_if_missing("02_data/README.md", DATA_README):
        created.append("02_data/README.md")
    if write_if_missing("01_literature/README.md",
                        "# 文献目录\n\n- `refs.json`：题录（由 lit_search.py / refs_import.py 生成）\n"
                        "- `references.bib`：BibTeX\n- `pdf/`：PDF（fetch_oa.py 或人工下载）\n"
                        "- `notes/`：阅读笔记（一篇文献一个 md）\n"):
        created.append("01_literature/README.md")
    if write_if_missing(".gitignore",
                        "*.log\n*.log.prev\n02_data/raw/*\n02_data/clean/*\n"
                        "04_output/**/*.rtf\n05_paper/*.docx\n~$*\n"):
        created.append(".gitignore")

    if args.template:
        src = Path(args.template)
        if src.is_file():
            dst = root / "00_admin" / ("学校模板" + src.suffix)
            if not dst.exists():
                dst.write_bytes(src.read_bytes())
                created.append(str(dst.relative_to(root)))
        else:
            print(f"[WARN] 模板不存在: {src}", file=sys.stderr)

    print(f"[OK] 项目: {root}")
    for d in DIRS:
        print(f"  {d}/")
    print(f"\n新建文件 {len(created)} 个：")
    for rel in created:
        print("  " + rel)
    print("\n下一步：")
    print("  1) 在 05_paper/outline.md 写研究问题与假设")
    print("  2) 用 econ-literature 建 01_literature/refs.json")
    print("  3) 把原始数据放进 02_data/raw/，再跑 econ-data 的 data_probe.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
