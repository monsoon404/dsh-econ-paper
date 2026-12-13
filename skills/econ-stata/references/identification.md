# 识别策略手册（IV / DID / RDD / PSM）

本文件只讲“怎么把识别策略落成代码和表述”，不展开证明。目标是让审稿人看到：假设写清、诊断做了、失败也如实报告。

## 1. 先写 estimand

- **ATE / ATT**：处理对谁的因果效应？
- **LATE**：IV 识别的是哪一群边际者？
- **局部平均处理效应**：RDD 只在断点附近成立。

写不出“识别的是谁、依赖什么变异”，说明设计还没想清。

## 2. 工具变量（IV / 2SLS）

### 2.1 三条假设

1. **相关性**：一阶段系数显著，F 足够大；
2. **外生性/排他性**：工具只通过内生变量影响结果（不可检验，靠理论/制度论证）；
3. **单调性**：处理对工具的响应方向一致（LATE 解释需要）。

### 2.2 弱工具诊断

| 统计量 | Stata 标量 | 经验阈值 |
|---|---|---|
| KP rk LM（不可识别） | `e(idstat)`, `e(idp)` | p < 0.05 |
| Cragg-Donald F | `e(cdf)` | 与 Stock-Yogo 临界值比 |
| KP Wald F | `e(widstat)` | 单工具 16.38；双工具 19.93（10% 最大偏误） |
| Hansen J（过度识别） | `e(j)`, `e(jp)` | p > 0.1 才不拒绝 |

恰好识别时 Hansen J 不适用，表注写“恰好识别，无法检验过度识别约束”，不要留空或写 0。

### 2.3 同群均值 IV 的构造

同行业/同省其他企业均值必须剔除本企业（leave-one-out）：

```stata
bysort ind2n year: egen imean = mean(service_ratio)
bysort ind2n year: egen in = count(service_ratio)
gen IV_serv = (imean * in - service_ratio) / (in - 1)
drop imean in
```

滞后：

```stata
sort stkcd year
bysort stkcd: gen IV_serv_l = IV_serv[_n-1] if stkcd == stkcd[_n-1]
```

### 2.4 固定效应与识别变异

同群均值 IV 的变异在“行业—年份”层面。加企业 FE 会吸收组内时间变异，加行业 FE 会吸收工具变量的截面变异。实测弱工具 F 可降到 0.17/0.62。

可行组合：
- 混合回归 `ivreg2 y controls (x = z), robust cluster(stkcd)`；
- 仅年份 FE `ivreghdfe y controls (x = z), absorb(year) vce(cluster stkcd)`。

**不要**为了让表“看起来更严格”而加与企业/行业 FE，除非工具变量的变异层级支持。

### 2.5 排除性约束的论证

写制度背景：工具为什么影响 X、为什么不直接影响 Y；列举可能的替代渠道并做安慰剂/过度识别检验。无法论证时，把结论降级为“条件相关”。

## 3. 双重差分（DID）与事件研究

### 3.1 基本设定

```stata
gen did = (year >= treat_year) if !missing(treat_year)
replace did = 0 if missing(did)
reghdfe Y did $controls, absorb(stkcd year) vce(cluster stkcd)
```

**不要**用 `replace did=1 if did[_n-1]==1` 逐期传播；非平衡面板有年份缺口时会错误回退为 0。

### 3.2 平行趋势与事件研究

```stata
* 生成相对年份（以 -1 为基期）
gen rel = year - treat_year
forvalues k = 5(-1)2 {
    gen pre`k' = (rel == -`k')
}
forvalues k = 0/5 {
    gen post`k' = (rel == `k')
}
reghdfe Y pre5 pre4 pre3 pre2 post0 post1 post2 post3 post4 post5 $controls, ///
    absorb(stkcd year) vce(cluster stkcd)
```

- 基期固定为 -1；共线性时去掉一个前置期；
- 画事件研究图，标 95% CI；
- 前置系数应接近 0 且不显著；若显著，说明预期效应/趋势差异，需讨论。

### 3.3 交错 DID（staggered adoption）

TWFE 在交错处理+异质处理效应下会有负权重偏误（Goodman-Bacon）。处理方式：

- 报告 TWFE 结果，同时用 Callaway-Sant'Anna（`csdid`）、Sun-Abraham（`eventstudyinteract`）、Borusyak 等估计量做稳健性；
- 不要只跑 TWFE 就宣称因果；
- 处理组/控制组构成、队列规模要报告。

### 3.4 聚类

政策在省/行业层面时，聚类到政策层级；聚类数少用 wild bootstrap（`boottest`）。个体层面政策但只有少数处理省时，常规聚类 SE 会低估。

## 4. 断点回归（RDD）

### 4.1 步骤

1. 画断点图（`rdplot`）；
2. 选择带宽（`rdbwselect`），报告多个带宽；
3. 局部线性回归（`rdrobust`），报告偏差校正稳健 SE；
4. 操纵检验（`rddensity`，McCrary）；
5. 协变量平衡（断点两侧）；
6. 甜甜圈检验（剔除断点附近观测）；
7. 安慰剂断点。

```stata
rdplot Y running, c(0) p(1)
rdrobust Y running, c(0) p(1) kernel(triangular)
rddensity running, c(0)
```

报告：带宽、核、多项式阶数、有效样本、断点两侧均值。

### 4.2 常见问题

- 断点由政策门槛决定，但个体能操纵 running variable（考试分数、贫困线）；
- 带宽太宽导致线性假设不成立；
- 只用全样本高阶多项式（易过拟合）；
- 不报告有效 N。

## 5. 倾向得分匹配（PSM）与选择偏差

PSM 只能处理**可观测**混杂；不能替代 IV/DID 处理未观测混杂。

```stata
set seed 20261205
psmatch2 treat $controls, out(Y) logit neighbor(1) common caliper(0.05)
pstest $controls, both
```

报告：
- 匹配前后平衡性（标准化偏差 < 10%）；
- 共同支撑（on support 样本量）；
- 匹配方法/卡尺/是否放回；
- 处理组与对照组样本量；
- 匹配后回归（含控制变量）与未匹配结果对比。

**不要**只报匹配后显著的结果；匹配会丢样本，需说明。

## 6. 机制 vs 中介

- **机制**：D → M 的 reduced form，加上理论论证 M 是渠道；
- **中介**：需要更强假设（M 外生、无交互），多数观测数据做不到；
- 不要把“M 显著”直接写成“中介效应占比 x%”；
- 机制变量本身可能是坏控制（D 的结果、Y 的同期结果）。

## 7. 结果表述模板

IV：

> 表 X 报告工具变量估计。第（1）列 KP-Wald F 为 116.54，拒绝弱工具；第（2）列加入第二件工具后 Hansen J 的 p 值为 0.xx，不能拒绝过度识别约束。核心系数为……，与基准结果方向一致/更大。受限于工具变量的排他性，本文将其解释为 LATE。

DID：

> 图 X 的事件研究显示，政策前各期系数均在 0 附近且不显著，政策后系数逐步上升，支持平行趋势。表 Y 的 TWFE 估计为……；考虑到交错处理，采用 Callaway-Sant'Anna 估计量后结果保持稳健（附录表 Z）。

RDD：

> 断点两侧协变量平衡（表 X），McCrary 密度检验 p=0.xx，未发现操纵。基准带宽 h=……，局部线性估计为……；在 0.5h–1.5h 带宽下结果稳定。

## 8. 交付前检查

- [ ] 识别假设写清，且与表注一致；
- [ ] 弱工具/平行趋势/操纵/平衡性诊断至少各有一张图或表；
- [ ] 失败或反向结果如实报告；
- [ ] 结论措辞与识别强度匹配（相关 vs 因果 vs LATE）；
- [ ] 每个 N 的构成可解释；
- [ ] 代码可复现（种子、版本、样本规则）。
