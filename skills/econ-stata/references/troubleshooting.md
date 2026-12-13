# Stata 排障手册

先按“症状”定位，再看 `r()` 错误码。90% 的问题出在四类：路径、变量名/类型、排序/面板、语法逗号。

## 1. 症状速查

| 症状 | 最可能原因 | 立刻做什么 |
|---|---|---|
| 日志完全没生成 | do 路径不是绝对路径；Stata 授权被占；进程没起来 | 用 `stata_run.py --json-out` 看 `reason`；`tasklist` 查残留 Stata |
| 日志有 `. do ...` 但第一行报错 | do 文件带 UTF-8 BOM | `stata_run.py` 会自动去 BOM；手写时用无 BOM UTF-8 |
| `variable X not found`，但 CSV 里明明有 | `import delimited` 默认小写变量名 | 导入加 `case(preserve)`，或统一用小写 |
| 表整行空白（如 KP F） | `stats()` 里写了不存在的 `e()` 标量 | 用 `e(widstat)`、`e(cdf)`、`e(j)`；写错不报错只留空 |
| N 显示 `2.79e+04` | `stats()` 缺 `fmt()` | `stats(N, fmt(%9.0f))` |
| 系数行有，标准误行错位 | `esttab` 的 `se` 与 `b` 精度/选项冲突 | 同时写 `b(%9.4f) se(%9.4f)` |
| 回归报 `insufficient observations` | 样本筛选/FE 吸收后无变异 | 看 `tab`、`count if`、`misstable` |
| 核心变量被 omitted | 与 FE 共线/无组内变异 | `xtsum`、`reghdfe` 的 `absorb()` 是否吸收 |
| 一阶段 F 极低 | FE 吸收了 IV 变异 | 降 FE 层级（见 `identification.md`） |
| 中文乱码 | 日志编码/终端编码 | `stata_run.read_text` 按 utf-8→gb18030 回退 |
| Stata 闪退 | 授权/内存/路径含特殊字符 | 换短路径；关闭其他实例；`set maxvar` |

## 2. 错误码

| 代码 | 含义 | 常见原因与修复 |
|---|---|---|
| `r(9)` | assertion is false | `assert` 条件不成立；检查数据 |
| `r(100)` | varlist not allowed | 命令不接受变量列表；查 help |
| `r(106)` | invalid name | 变量名含中文/空格/数字开头；重命名 |
| `r(107)` | invalid %format | `%9.4f` 写错；检查格式串 |
| `r(109)` | type mismatch | 字符串当数值用；`destring`/`tostring` |
| `r(110)` | already defined | 变量/程序重名；`capture drop` 或改名 |
| `r(111)` | variable not found | 大小写、导入小写、变量未生成、FE 名写错 |
| `r(133)` | undefined c() | 如 IC 版没有 `c(mp)`；删掉或 `capture` |
| `r(148)` | too few variables | 命令缺参数 |
| `r(198)` | invalid syntax | 逗号/括号/引号/选项拼写；看日志上一行 |
| `r(199)` | unrecognized command | 首行 BOM、命令拼写、ado 未安装 |
| `r(430)` | convergence not achieved | 模型太复杂/分离；减变量、换优化器、检查异常值 |
| `r(451)` | repeated time values within panel | `xtset` 前 `duplicates drop id time` |
| `r(459)` | not sorted | `sort id time` 后再用 `[_n-1]` |
| `r(503)` | conformability error | 矩阵维度不匹配；检查 `matrix` 操作 |
| `r(601)` | file not found | 路径错/相对路径；用绝对路径 |
| `r(603)` | file could not be opened | 被 Excel/Word 占用；关闭文件 |
| `r(610)` | file already exists | `replace` 或换名 |
| `r(908)` | matsize too small | `set matsize 11000`（Stata 16+ 多不需要） |
| `r(2000)` | no observations | 筛选条件太严/FE 后无样本 |
| `r(2001)` | insufficient observations | 参数太多/样本太少 |

## 3. 五类高频事故

### 3.1 导入后变量名变了

```stata
import delimited using "panel.csv", varnames(1) case(preserve) clear
describe, short
```

`import excel` 保留大小写；`import delimited` 默认小写。spec/do 中统一口径，或在导入后 `rename (size lev) (Size Lev)`。

### 3.2 字符串行业代码进 `absorb()` / `cluster()`

```stata
capture confirm numeric variable ind2
if _rc encode ind2, gen(ind2n)
else rename ind2 ind2n
```

`reghdfe` 的 `absorb()` 不接受字符串；`encode` 后保留原标签。

### 3.3 面板不唯一 / 有缺口

```stata
duplicates report stkcd year
isid stkcd year
xtset stkcd year
xtdescribe
```

`xtset` 报 repeated time values：先去重；有缺口不影响 FE 回归，但滞后项会产生缺失。

### 3.4 `reghdfe` 删 singleton

日志出现 `dropped N singleton observations` 是正常的；但 N 会变小，论文要交代。若 singleton 很多，检查面板构造/行业分类是否过细。

### 3.5 `esttab` 表与日志不一致

- 先确认跑的是最新 do（看日志时间与 `ECON_DONE`）；
- 再看 `results.csv` 是否被旧运行 append（生成器每次 `erase`）；
- 最后核对 `esttab` 的 `keep()` 是否漏了核心变量、`stats()` 名是否写错。

## 4. 诊断命令

```stata
* 环境
di c(stata_version) " " c(flavor) " " c(os)
sysdir
which reghdfe
which estout

* 数据
describe, short
codebook stkcd year, compact
misstable summarize
duplicates report stkcd year
xtdescribe

* 模型
reghdfe ... , absorb(...) vce(cluster ...)   // 看输出表头 N/F
estimates dir
matrix list e(b)
di e(N) " " e(r2_a)
```

## 5. 运行器排障

```bash
python scripts/stata_run.py job.do --json-out run.json
python -c "import json;d=json.load(open('run.json'));print(d['reason'],d['error'])"
```

| `reason` | 处理 |
|---|---|
| `stata_not_found` | `--stata "D:/Stata18/StataMP-64.exe"` 或设 `STATA_EXE` |
| `do_file_missing` | 路径含空格/中文时用引号；确认绝对路径 |
| `no_log` | 60 秒无日志：查授权占用、路径、BOM |
| `stata_error` | 看 `error.context` 最后 10 行，通常是 `r(111)/r(198)` |
| `timeout` | 加 `--timeout`；先跑小样本；查死循环/网络安装包 |
| `incomplete` | 日志无 `end of do-file` 也无 `r()`：可能被强杀/崩溃 |

## 6. 预防清单

- [ ] do 文件 UTF-8 无 BOM，路径绝对；
- [ ] 包检查在前，`ssc install` 只在缺失时执行；
- [ ] 每步 `di` 标记（如 `STEP_1_DONE`），便于定位；
- [ ] 导入后 `describe`/`isid` 自检；
- [ ] 模型后立刻导出 `results.csv`，不要等最后；
- [ ] 日志保留 `.prev`，不覆盖唯一证据；
- [ ] 重跑前清空旧表/旧结果（生成器已做）。
