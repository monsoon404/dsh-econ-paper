# 检索与综述操作手册

## 1. 先写检索计划（一页纸）

在动手检索前写清：

| 项 | 内容 |
|---|---|
| 研究问题 | 一句话 |
| 核心概念 | 自变量/因变量/机制/方法 |
| 中英文同义词 | 每个概念至少 3 个 |
| 数据库 | OpenAlex/Crossref/CNKI/WoS… |
| 时间范围 | 经典不限 + 近 5 年 |
| 纳入/排除 | 主题、质量、可得性 |
| 记录方式 | `refs.json` + 阅读矩阵 |

检索计划本身就是论文“文献检索”小节的素材。

## 2. 概念拆解与同义词

### 2.1 中文

| 概念 | 同义词/近义词 | 排除词 |
|---|---|---|
| 服务型制造 | 制造业服务化、服务化、服务增强 | 服务业（不同概念） |
| 全要素生产率 | TFP、生产率、效率 | 劳动生产率（不同口径） |
| 融资约束 | 信贷约束、资金约束 | — |
| 数字化转型 | 数字化、数字技术、智能制造 | — |

### 2.2 英文

| 概念 | 同义词 |
|---|---|
| servitization | service transition, service-oriented manufacturing, product-service system |
| total factor productivity | TFP, productivity, firm performance |
| financing constraints | credit constraints, financial constraints |
| digital transformation | digitalization, Industry 4.0, smart manufacturing |

### 2.3 检索式

```
# 中文（知网）
主题 = (服务型制造 + 制造业服务化 + 服务化) AND 主题 = (全要素生产率 + TFP)
# 英文（WoS）
TS=(servitization OR "service-oriented manufacturing") AND TS=("total factor productivity" OR TFP)
```

- `+`/`OR` 扩大召回，`*`/`AND` 提高精度；
- 先宽后窄：先主题，再篇名/关键词；
- 记录每次检索式、日期、命中数（写进论文或附录）。

## 3. 数据库操作

### 3.1 知网

1. 机构登录（用户完成）；
2. 高级检索 → 主题/篇名/关键词/摘要；
3. 筛选年份、来源类别（CSSCI/北大核心）；
4. 勾选文献 → 导出 → 选择“参考文献”（纯文本）或“EndNote”/“RIS”；
5. 导出文件交给 `refs_import.py`。

**不要**试图用脚本请求知网检索页；JS 渲染 + 登录 + 反爬。

### 3.2 Web of Science / Scopus

1. 机构登录；
2. 基本检索/高级检索；
3. 导出 RIS/EndNote（含摘要）；
4. `refs_import.py` 解析。

### 3.3 OpenAlex / Crossref

`lit_search.py` 已封装。注意：
- OpenAlex 无 key 有共享日额度，额度用尽会 403；设 `OPENALEX_API_KEY`；
- Crossref 建议设 `CROSSREF_MAILTO`（polite pool）；
- Semantic Scholar 常 429，非必要不用。

## 4. 滚雪球

### 4.1 向后（找经典）

综述/教材/顶刊论文的参考文献列表 → 找到奠基作 → 查原文。

### 4.2 向前（找前沿）

- OpenAlex：`cited_by_count` 排序，或看某文的 `cited_by`；
- Google Scholar“被引用”；
- WoS 引文报告。

### 4.3 作者/期刊追踪

- 锁定 3–5 位高产作者，检索其全部相关论文；
- 顶刊定向：经济研究、管理世界、中国工业经济、Journal of Finance、AER、QJE、JPE、Econometrica。

## 5. 筛选（可写成 PRISMA 式流程）

```
检索命中 N
  → 去重后 N1
  → 题名/摘要筛选后 N2
  → 全文可得/通读后 N3
  → 最终纳入综述 N4
```

排除理由分类：主题不符、非实证/非同行评议、无法获取全文、重复发表、质量不足。

在论文里报告 N、N1…N4 与排除理由，比“本文梳理了相关文献”更可信。

## 6. 阅读矩阵

每篇文献一行，边读边填：

| 字段 | 说明 |
|---|---|
| 编号 | 与 `refs.json` 的 id 对应 |
| 研究问题 | 一句话 |
| 数据 | 样本、期间、来源 |
| 方法 | FE/IV/DID/RDD… |
| 核心结论 | 系数方向/显著性/经济意义 |
| 机制 | 作者提出的渠道 |
| 局限 | 作者承认的/你看出的 |
| 与本文关系 | 支持/分歧/补缺 |
| 可引用点 | 具体到页码/段落 |
| 核实状态 | 已读原文/仅摘要 |

矩阵放 `01_literature/notes/`，一篇文献一个 md 或一张总表。

## 7. 综述组织

推荐结构（经济学实证论文）：

1. **概念界定**：定义演进与分歧；
2. **测度方法**：变量如何测，各方法优劣；
3. **关系研究**：既有结论、分歧点、方法差异；
4. **机制研究**：渠道与证据；
5. **述评与缺口**：不足 → 本文边际贡献。

写法：
- 按主题组织，不按时间流水账；
- 每段有“观点 + 证据 + 评价”，不是“某文发现…”的堆砌；
- 引用具体到观点，不泛泛“已有研究”；
- 段末回到本文。

## 8. 缺口陈述模板

> 已有研究在 A 方面形成了共识，但在 B 方面仍存在分歧；C 研究多基于发达国家/特定行业，对中国 D 情境的证据有限；同时，E 方法难以处理 F 问题。本文利用 G 数据与 H 识别策略，试图在 I 方面补充。

缺口要具体、可检验，不要“研究较少”四个字。

## 9. 检索日志模板

```markdown
## 检索日志 2026-12-05
- 数据库：OpenAlex
- 检索式：servitization AND ("total factor productivity")
- 限定：2015–2026，英文
- 命中：143；去重后 120；纳入 18
- 备注：OpenAlex 额度不足时改用 Crossref
```

日志放 `01_literature/search_log.md`，复现时能说清“怎么找到这些文献”。

## 10. 常见错误

| 错误 | 后果 |
|---|---|
| 凭记忆写参考文献 | 学术不端 |
| 用搜索摘要代替原文 | 观点/数据错 |
| 只引支持自己的文献 | 选择性引用 |
| 综述按时间罗列 | 没有脉络与缺口 |
| 引用格式混用 | 排版返工 |
| 不记录检索式/日期 | 不可复现 |
| 把 working paper 当正式发表 | 引用信息错 |
