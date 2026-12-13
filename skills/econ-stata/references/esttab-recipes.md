# esttab 配方

`esttab` 是 `estout` 包的一部分。所有配方在 Stata 18 + estout 上可用；先 `ssc install estout, replace`。

## 1. 基准 RTF 表

```stata
esttab m1 m2 m3 using "`outdir'/表5-2.rtf", replace ///
    keep(service_ratio) ///
    b(%9.4f) se(%9.4f) ///
    star(* 0.1 ** 0.05 *** 0.01) ///
    stats(N r2_a, fmt(%9.0f %9.4f) labels("N" "调整R²")) ///
    mtitles("(1) 无控制" "(2) 加控制" "(3) 行业×年份FE") ///
    label ///
    addnotes("括号内为企业层面聚类稳健标准误；***、**、* 分别表示 1%、5%、10% 显著。")
```

要点：
- `keep()` 只保留核心变量；控制变量不逐行展示，用表注“已控制”；
- `stats()` 必须带 `fmt()`，否则 N 成科学计数法；
- `mtitles()` 的列序 = 模型创建序，不按变量名/组别自动排；
- `label` 用变量标签；若标签是中文，确保文件编码 UTF-8。

## 2. CSV（机器可读）

```stata
esttab m1 m2 m3 using "表5-2.csv", replace csv ///
    keep(service_ratio) b(%9.10f) se(%9.10f) ///
    star(* 0.1 ** 0.05 *** 0.01) ///
    stats(N r2_a, fmt(%9.0f %9.10f) labels("N" "adj_r2")) ///
    mtitles("M1" "M2" "M3") nomtitles
```

注意：
- `csv` 输出会带 `="..."` 包裹和 BOM，Excel 可直接打开；Python 读取时用 `encoding="utf-8-sig"`；
- `nomtitles` 去掉模型编号行，列名更干净；
- 机器可读的最终事实仍以 `results.csv` 为准，CSV 表只用于粘贴/核对。

## 3. LaTeX

```stata
esttab m1 m2 m3 using "表5-2.tex", replace booktabs ///
    keep(service_ratio) b(4) se(4) star(* 0.1 ** 0.05 *** 0.01) ///
    stats(N r2_a, fmt(0 4) labels("N" "Adj. R\$^2\$")) ///
    mtitles("(1)" "(2)" "(3)") ///
    addnotes("Clustered SE in parentheses.")
```

`booktabs` 需要 LaTeX `booktabs` 宏包；中文论文一般用 RTF/Word，不常用。

## 4. IV 表

```stata
esttab iv1 iv2 using "表5-3.rtf", replace ///
    keep(service_ratio) b(%9.4f) se(%9.4f) ///
    star(* 0.1 ** 0.05 *** 0.01) ///
    stats(N idstat cdf widstat j jp, ///
          fmt(%9.0f %9.4f %9.4f %9.4f %9.4f %9.4f) ///
          labels("N" "KP rk LM" "CD F" "KP Wald F" "Hansen J" "Hansen p")) ///
    mtitles("(1) 单工具" "(2) 双工具") ///
    addnotes("Stock-Yogo 10% 临界值：单工具 16.38，双工具 19.93；恰好识别无 Hansen J。")
```

标量真名：

| 量 | 标量 |
|---|---|
| KP rk LM / p | `e(idstat)` / `e(idp)` |
| Cragg-Donald F | `e(cdf)` |
| KP Wald F | `e(widstat)` |
| Hansen J / p | `e(j)` / `e(jp)` |
| N / R² | `e(N)` / `e(r2)` / `e(r2_a)` |

## 5. 描述统计表

```stata
estpost summarize tfp service_ratio Size Lev ROA, detail
esttab using "表5-1.rtf", replace ///
    cells("count mean sd min p50 max") ///
    noobs nonumber ///
    collabels("N" "均值" "标准差" "最小值" "中位数" "最大值")
```

`estpost` 后不能再 `eststo` 回归；单独一段跑。

## 6. 分组/面板表

```stata
esttab m1 m2 m3 m4 using "表5-4.rtf", replace ///
    keep(service_ratio) b(%9.4f) se(%9.4f) ///
    mgroups("全样本" "国有企业" "非国有企业", pattern(1 0 0 0)) ///
    mtitles("(1)" "(2)" "(3)" "(4)")
```

`mgroups` 的 `pattern` 必须与列数匹配；分组列序仍按创建序，务必用 N 反推。

## 7. 系数图

```stata
coefplot m1, keep(service_ratio) xline(0) ///
    ci(95) msymbol(O) color(navy) ///
    title("核心系数与 95% 置信区间")
```

多模型：

```stata
coefplot (m1, label("无控制")) (m2, label("加控制")), ///
    keep(service_ratio) xline(0) ci(95) legend(rows(1))
```

## 8. 常见错误

| 现象 | 原因 | 修复 |
|---|---|---|
| 整行空白 | `stats()` 标量不存在 | 用上表真名；`capture` 检查 |
| N 科学计数法 | 缺 `fmt()` | `fmt(%9.0f)` |
| 系数有、SE 无 | `se` 选项拼写/模型未存 | `eststo` 后再 `esttab` |
| 列标题错位 | `mtitles` 数量与模型数不一致 | 数一遍模型数 |
| 表格缺列 | `keep()` 写了不存在的变量 | `describe` 核对 |
| 中文乱码 | 文件编码/Word 字体 | 用 UTF-8；Word 里设中文字体 |
| `esttab` 命令未找到 | estout 未装 | `ssc install estout` |
| 表注不换行 | `addnotes()` 太长 | 拆成多条 `addnotes()` 或缩短 |

## 9. 交付检查

- [ ] 每个表有表号、表题、表注；
- [ ] 表注含：被解释变量、FE、聚类、SE 类型、星号、样本期；
- [ ] 列数与模型数一致；
- [ ] N 为整数；
- [ ] 核心系数与 `results.csv` 一致；
- [ ] 表内无空行/空列/科学计数法；
- [ ] 三线表（RTF 默认无线条，插入 Word 后检查）。
