# 面板清洗协议

本文件是 `clean_panel.py` 与 `clean_panel.do` 的规则说明。核心：**先诊断，再处理；每个处理留痕；顺序不能乱。**

## 1. 固定顺序

```
读取 → 类型规范化 → 合并附表 → 派生变量 → 同群均值 IV → 样本筛选
     → 经济边界 → 缩尾 → 显式填充 → 面板核验
```

为什么：
- **先合并再缩尾**：否则后并入的极端值逃过缩尾；
- **先边界再缩尾**：数据错误置缺失，真实极端值才缩尾；
- **先派生再缩尾**：`ln_size`、比率等派生变量也应纳入缩尾判断（若适用）；
- **填充最后**：只在有明确理由时做，且记录。

## 2. 类型规范化

| 问题 | 处理 |
|---|---|
| 股票代码 `000001` 被读成 1 | 按字符串读；`stkcd` 设 `str` |
| 年份 `2010.0` | 转整数年 |
| 数值列混入 `--`、`—`、`NA` | 转缺失，再 `to_numeric` |
| 行业代码是字符串 | `encode` 成数值因子（Stata）或保留字符串（Python） |
| 日期 `2010-12-31` | 派生 `year`；保留原日期 |

## 3. 经济边界（置缺失，不缩尾）

以下是**常见**边界，不是万能规则；必须结合变量定义与样本判断。

| 变量 | 合理范围 | 说明 |
|---|---|---|
| 资产负债率 `Lev` | [0, 1]（或 0–100%） | >1 可能资不抵债，需单独判断，不一律删 |
| 总资产收益率 `ROA` | 约 [-1, 1] | 极端亏损可能 < -1，需看定义 |
| 净资产收益率 `ROE` | 约 [-1, 1] | 分母接近 0 时会爆炸 |
| 营业收入增长率 | 约 [-1, 5] | 重组/并表会异常 |
| 研发费用率 `rd` | [0, 100]（百分比口径） | 实测出现过 4,169,379%，是数据错误 |
| 托宾 Q `TobinQ` | >0 | 实测出现过 17.68 的异常值，需查 |
| 市净率 `PB` | >0 | 负净资产时无意义 |
| 持股比例 | [0, 1] 或 [0, 100] | 注意百分数/小数口径 |
| 年龄 `FirmAge` | ≥0 | 负值/超大值查 |
| 专利/研发人员 | ≥0 | 计数变量不缩尾 |

处理：

```stata
count if !missing(rd) & rd > 100
list stkcd year rd if rd > 100 in 1/20
replace rd = . if !missing(rd) & rd > 100
```

```python
# clean_panel.py 配置
"bounds": {"rd": {"max": 100}, "Lev": {"min": 0, "max": 1}}
```

**先 `list` 具体观测**：可能是单位错（元 vs 万元）、分母错、录入错，也可能是真实的困境企业。不要盲目删。

## 4. 缩尾 vs 截尾

| 方法 | 做法 | 样本量 | 适用 |
|---|---|---|---|
| 缩尾 winsorize | 极端值压到 p1/p99 | 不变 | 经济学实证默认 |
| 截尾 trim | 删除 p1/p99 之外 | 减少 | 极端值确认是错误但无法修正 |
| 对数变换 | `ln(x)` / `ln(x+1)` | 不变 | 右偏的规模/计数变量 |

规则：
- 连续变量才缩尾；虚拟变量、计数变量、已取对数的变量不缩尾；
- 常用 1%/99%；稳健性可用 2.5%/97.5% 或 5%/95%；
- 缩尾后报告边界值与被处理观测数；
- **缩尾不改变 N**，截尾改变 N，论文要区分。

```stata
foreach v in ROA Growth TobinQ {
    quietly summarize `v', detail
    local lo = r(p1)
    local hi = r(p99)
    replace `v' = `lo' if !missing(`v') & `v' < `lo'
    replace `v' = `hi' if !missing(`v') & `v' > `hi'
}
```

## 5. 缺失值

### 5.1 先分类

| 类型 | 例子 | 处理 |
|---|---|---|
| 结构性缺失 | 未披露研发费用；该年无此字段 | 保留；需要时填 0 + 虚拟变量，并说明 |
| 随机缺失 | 个别企业某年财务指标缺失 | 保留；回归 listwise；可插值 |
| 不可观测 | 变量本身不存在 | 不要造数据 |

### 5.2 插值

仅用于连续、平滑、随机缺失的变量：

```stata
bysort stkcd (year): ipolate ROA year, gen(ROA_i) epolate
```

必须报告：插值变量、插值比例、方法、稳健性（插值 vs 不插值）。

**不要**：
- 用全样本均值填（会压缩方差、制造虚假精度）；
- 对政策变量/虚拟变量插值；
- 缺失 >30% 还插值；
- 插值后不说明。

### 5.3 填 0 的唯一理由

“该观测确实为 0”而不是“没数据”。例如：企业当年没有专利申请，专利数可以为 0；但“未披露研发费用”不能填 0。填 0 必须在 codebook 写 reason，并做“加不加 0 填充”的稳健性。

## 6. 合并

```stata
preserve
import excel using "附表.xlsx", firstrow clear
keep stkcd year digital
duplicates drop stkcd year, force
tempfile aux
save `aux'
restore

merge m:1 stkcd year using `aux', keep(match master) nogen
```

检查：
- 键类型一致（都字符串或都数值）；
- 附表无重复键；
- 匹配率（`Matched` / `Not matched`）；
- 匹配率低是否因为年份/样本口径不同；
- merge 后变量名冲突（`_merge`、后缀）。

`clean_panel.py` 会输出 `matched`、`match_rate_pct`，并在 <50% 时警告。

## 7. 面板

```stata
isid stkcd year
xtset stkcd year
xtdescribe
```

- 非平衡面板是常态（上市/退市/停牌），不影响 FE 回归；
- 有缺口时滞后项会缺，IV 样本会变小；
- 政策变量用 `year >= treat_year` 一次判定，不要逐期传播；
- 组内均值 IV 用 leave-one-out，且注意识别变异层级（见 `econ-stata/references/identification.md`）。

## 8. 派生变量

| 变量 | 公式 | 注意 |
|---|---|---|
| `ln_size` | `ln(资产总计)` | 资产为 0/负 → 缺失 |
| `ln_patent` | `ln(专利数 + 1)` | 避免 ln(0) |
| `service_ratio` | 服务收入 / 营业收入 | 分母为 0 → 缺失 |
| `growth` | (本期 - 上期)/上期 | 上期为 0/负 → 缺失或另处理 |
| `SA` | `-0.737*Size + 0.043*Size^2 - 0.040*Age` | 按原文口径 |
| `Lev` | 负债/资产 | 注意百分数口径 |

派生后检查：缺失是否突然增加、极值是否合理、与原始变量相关性。

## 9. 清洗后核验

```stata
summarize TobinQ Growth ROE, detail
count if missing(tfp)
duplicates report stkcd year
isid stkcd year
tab did
estpost summarize $vars
esttab using "描述统计.rtf", cells("count mean sd min max") replace
```

- [ ] 缩尾生效（min/max 在边界内）；
- [ ] 关键变量缺失计数；
- [ ] 无重复 `(id, time)`；
- [ ] 面板年份覆盖；
- [ ] 处理组占比；
- [ ] 描述统计符合经济常识；
- [ ] 审计日志完整。

## 10. 真实事故（引以为戒）

| 事故 | 原因 | 教训 |
|---|---|---|
| 正文称“已缩尾”，样本仍有 TobinQ=17.68 | 先缩尾后 merge | 缩尾必须在所有 merge 之后 |
| rd 最大值 4,169,379% | 单位/分母错误 | 先边界置缺失，再缩尾 |
| merge 后 N 骤降 | 键类型不一致/附表重复 | 先 `isid`、统一类型、去重 |
| 插值后系数变显著 | 插值主导 | 缺失 >30% 不插值；做稳健性 |
| 政策变量缺口后回退为 0 | 逐期传播 | 用 `year >= treat_year` |
| 同群均值 IV 与自身机械相关 | 未剔除本企业 | leave-one-out |
