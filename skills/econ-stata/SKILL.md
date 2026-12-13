---
name: econ-stata
description: Use when an empirical economics paper needs Stata regression code generated or run — reghdfe/ivreg2/ivreghdfe, fixed effects, clustering, baseline/robustness/mechanism/heterogeneity/endogeneity tables, esttab export, do-file debugging, or reconciling paper numbers with regression output. Triggers include Stata, 回归, 固定效应, 工具变量, IV, DID, 稳健性, 机制, 异质性, reghdfe, esttab, do 文件, 结果不显著, 表格空白.
---

# Stata 回归生成与运行

把“写 do 文件 → 跑 Stata → 导出表 → 核对数字”做成可复现流水线。核心原则：**代码由 spec 生成，结果由 Stata 产出，论文数字只认结果文件**。

## 0. 四条铁律

1. **数值只认日志/结果文件原文**。任何系数、标准误、t、p、N、F 都必须来自 `results.csv`、`.log` 或 esttab 表格。禁止凭记忆、凭上一轮对话、手工“修顺”。
2. **改了代码必须重跑并重新导出**。重跑后所有表、所有正文数字一起刷新；不允许只改一处。
3. **不显著就如实报告**。不替换变量、不增删控制变量、不改样本区间来凑显著（p-hacking）；写清系数、标准误、p 值与经济学解释。
4. **中介变量不进主回归**。中介变量是坏控制（bad control），会吸收处理效应；机制检验用一步法或独立方程。

## 1. 三十秒流程

```bash
# 1) 环境检查（版本/包/可写/授权）
python scripts/stata_doctor.py

# 2) 从 JSON spec 生成 do 文件（含 results.csv 导出器 + esttab 表）
python scripts/make_do.py spec.json

# 3) 批处理运行，等完成并解析 r() 报错
python scripts/stata_run.py "C:/project/03_code/analysis.do" --timeout 1800

# 4) 解析表格；同时保留 results.csv 作为事实来源
python scripts/parse_rtf.py "C:/project/04_output/表5-2.rtf" --check --json-out tables.json
python scripts/parse_log.py "C:/project/03_code/analysis.log" --json-out facts.json
```

事实文件约定（由 `make_do.py` 生成）：

```csv
model,term,stat,value
M1,service_ratio,b,.806260606948
M1,service_ratio,se,.0146519837687
M1,service_ratio,t,55.0274
M1,service_ratio,p,0
M1,_N,value,2400
M1,_r2_a,value,.974381594839
```

`econ-paper` 的 `verify_numbers.py` 直接读这个文件，所以**不要手工编辑它**。

## 2. 运行环境（Windows 实测，2026-12）

- 本机 Stata：`D:\Stata18\StataMP-64.exe`（18.0，IC 授权，单用户）。`stata_run.py` 会自动探测 `C:\Program Files\Stata*`、`D:\Stata*`、PATH 与 `STATA_EXE`。
- 批处理命令的四个必需条件（手写命令时缺一不可）：
  1. 用**绝对 Windows 路径**指向 do 文件；
  2. Windows 下参数是 `/e do`；
  3. 通过 MSYS2/Git-Bash 调用时设 `MSYS2_ARG_CONV_EXCL=/e`（runner 已设）；
  4. do 文件必须是 **UTF-8 无 BOM**。PowerShell `Set-Content -Encoding UTF8` 会写 BOM，Stata 第一行报 `clear is not a valid command name`；`stata_run.py` 会自动去掉 BOM。
- 批处理日志与 do 文件同名 `.log`；成功标志 `end of do-file`；报错是 `r(数字);`。**报错时 Stata 不会写 `end of do-file`**，所以 runner 把 `r(...)` 作为并行终止条件。
- 授权被占用（单用户）时日志可能为空或报 license；先 `tasklist` 查残留 Stata，再重试。

`stata_run.py` 关键行为：

| 行为 | 说明 |
|---|---|
| 日志轮转 | 旧 `x.log` 改名为 `x.log.prev`，不删除历史证据 |
| 超时 | 到时杀进程树，返回 `timeout` |
| 退出码 | 0 成功；3 找不到 Stata；4 do 不存在；5 超时；6 r() 报错；7 无日志 |
| JSON | `--json-out` 含 `ok/log/error/tail/elapsed_sec`，供 agent 决策 |

## 3. 用 spec 生成 do 文件

最小 spec（完整示例见 `assets/spec.example.json`）：

```json
{
  "data": {"path": "C:/proj/02_data/clean/panel.csv", "type": "csv"},
  "id": "stkcd", "time": "year",
  "controls": ["Size", "Lev", "ROA"],
  "cluster": "stkcd",
  "outdir": "C:/proj/04_output",
  "models": [
    {"name": "M1", "label": "(1) 无控制", "cmd": "reghdfe",
     "y": "tfp", "x": ["service_ratio"], "controls": [],
     "absorb": ["stkcd", "year"], "cluster": "stkcd"},
    {"name": "M2", "label": "(2) 加控制", "cmd": "reghdfe",
     "y": "tfp", "x": ["service_ratio"], "absorb": ["stkcd", "year"]},
    {"name": "IV1", "label": "(3) 工具变量", "cmd": "ivreghdfe",
     "y": "tfp", "endog": ["service_ratio"], "iv": ["IV_serv"],
     "absorb": ["year"], "cluster": "stkcd"}
  ],
  "table": {"file": "表5-2_基准回归.rtf", "keep": ["service_ratio"],
            "stats": ["N", "r2_a"], "notes": "括号内为聚类稳健标准误。"}
}
```

支持 `cmd`：`reghdfe`、`ivreghdfe`、`ivreg2`、`reg`、`areg`、`xtreg`。每个模型可覆盖 `controls`、`cluster`、`if`、`options`。`pre` 数组可放派生变量、样本限制等前置命令。

生成的 do 文件包含：包检查、数据导入、`xtset`、每个模型的 `eststo`、`results.csv` 导出器、RTF + CSV 表、`ECON_DONE` 标记。

**两个实测坑**：

- `import delimited` 默认把变量名转小写，spec 写 `Size` 会报 `variable Size not found`；生成器已加 `case(preserve)`。手写 do 时也要加。
- 表内 `stats()` 不带 `fmt()`，N 会输出 `2.79e+04`；`make_do.py` 已按变量自动加 `%9.0f` / `%9.4f`。

## 4. 四类检验的标准设定

| 目的 | 设定 | 要点 |
|---|---|---|
| 基准 | 双向 FE + 企业聚类 | `reghdfe y x controls, absorb(stkcd year) vce(cluster stkcd)` |
| 稳健性 | 换测度/换样本/换聚类/加控制 | 每列只改一个维度，表注写清 |
| 机制 | 政策冲击一步法，或“X→M”独立方程 | 不把 M 放进主回归；见 `references/identification.md` |
| 异质性 | 分组分别估计 | 分组边界在代码里 `di` 输出；不要靠 `h_*` 列名猜组别 |
| 内生性 | IV/2SLS、DID、RDD、PSM | FE 必须与工具变量变异层级匹配，见下节 |

**异质性列序陷阱**：`esttab` 的 `h_*` 通配符按创建序展开。必须用各列 N 或分组样本量反推对应关系；真实事故是把“大企业”组误读成“高技术”组。

## 5. 内生性：固定效应必须匹配识别变异

均值型 IV（同行业/同省其他企业均值）的识别变异在“行业—年份”层面。实测：

| 设定 | 一阶段/弱工具结果 | 结论 |
|---|---|---|
| `ivreghdfe ... absorb(stkcd year)` | KP-Wald F = 0.17 | 企业 FE 吸收识别变异，失效 |
| `ivreghdfe ... absorb(ind2n year)` | 一阶段 F = 0.62 | 行业 FE 吸收工具变量截面变异，失效 |
| `ivreg2 ... , robust` | KP-Wald F = 116.54 | 可行（混合回归） |
| `ivreghdfe ... absorb(year)` + 企业聚类 | KP-Wald F = 17.46 > 16.38 | 可行（仅年份 FE） |

判定：KP-Wald F 大于对应 Stock-Yogo 10% 临界值（单工具 16.38，双工具 19.93），双工具时 Hansen J 的 p > 0.1。恰好识别时 Hansen J 不适用，表注写明，不能留空。

## 6. esttab 导出（格式陷阱集中区）

```stata
esttab M1 M2 using "表5-2.rtf", replace ///
    keep(service_ratio) b(%9.4f) se(%9.4f) ///
    star(* 0.1 ** 0.05 *** 0.01) ///
    stats(N r2_a, fmt(%9.0f %9.4f) labels("N" "调整R²")) ///
    mtitles("(1)无控制" "(2)加控制") ///
    addnotes("括号内为企业层面聚类稳健标准误。") label
```

| 想要的量 | 正确标量 | 常见错误 |
|---|---|---|
| 不可识别 KP rk LM | `e(idstat)` / `e(idp)` | — |
| 弱工具 Cragg-Donald F | `e(cdf)` | — |
| 弱工具 KP Wald F | `e(widstat)` | `e(widp)`（不存在） |
| 过度识别 Hansen J | `e(j)` / `e(jp)` | `e(jstat)`（不存在） |
| Stock-Yogo 临界值 | 无标量，写 `addnotes()` | `e(widcrit)`、`e(cv10)`（不存在） |

统计量名写错**不报错**，只会整行空白；`parse_rtf.py --check` 会检测“整行空统计量”。

## 7. 结果核验清单（交付前逐项过）

```bash
python scripts/parse_rtf.py --dir "C:/proj/04_output" --check
python scripts/parse_log.py "C:/proj/03_code/analysis.log" --errors-only
```

- [ ] 每个模型都有 `end of do-file`，无 `r(...)`；
- [ ] `results.csv` 行数与模型/变量数一致，无重复模型行（生成器每次运行先清空）；
- [ ] 表内无科学计数法、无空统计量行、列数一致；
- [ ] 正文数字 = 表格数字 = `results.csv`/日志；
- [ ] 每个 N 的构成能解释：初始面板 → 控制变量缺失 → singleton 删除 → IV 滞后缺失；
- [ ] 星号与 p 值一致；负号、量级、百分数/小数口径一致；
- [ ] 重跑后所有表与正文一起更新。

## 8. 办不到 / 不要浪费时间

| 事项 | 原因 | 替代 |
|---|---|---|
| 绕过 Stata 授权或并发运行多个单用户实例 | 单用户 license | 关闭残留进程，串行跑 |
| 自动把 esttab RTF 变成 Word 三线表 | 样式需 Word/OOXML | `econ-paper` 的 `md2docx.py` 三线表或单独插入 RTF |
| 保证任意旧 do 文件直接可跑 | 变量名/路径/包版本随项目变 | 用 `stata_doctor.py` + `make_do.py` 重新生成 |
| 在 Stata 里做中文论文排版 | 不是 Stata 的职责 | 导出表后在 Word/Markdown 排版 |

## 参考文件

| 文件 | 何时读 |
|---|---|
| `references/regression-playbook.md` | 设计基准/稳健性/机制/异质性表，写表注与结果段落 |
| `references/identification.md` | IV/DID/RDD/PSM/事件研究的设计、假设、诊断与表述 |
| `references/troubleshooting.md` | 报错码、日志为空、表格空白、结果异常 |
| `references/esttab-recipes.md` | 复制可用的 esttab 参数组合（RTF/CSV/LaTeX） |
| `assets/spec.example.json` | 生成 do 文件的完整 spec 模板 |
| `scripts/*.py` | 运行、生成、解析、体检工具 |
