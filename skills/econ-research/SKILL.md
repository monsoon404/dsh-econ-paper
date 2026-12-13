---
name: econ-research
description: Use when starting or managing an empirical economics paper or thesis end to end — scoping the research question, planning literature/data/identification work, setting up the project, or deciding which econ skill to use next. Triggers include 经济学论文, 毕业论文, 开题, 实证研究, 计量论文, 研究设计, 论文流程, 帮我写论文, 实证分析.
---

# 经济学实证研究总控

这是一个**路由 + 质量门**技能：它不替代四个子技能，而是决定“现在该做什么、做到什么程度算过关、下一步交给谁”。

## 0. 先读：四个子技能

| 任务 | 加载 |
|---|---|
| 文献检索、题录导入、引用格式、OA PDF | `econ-literature` |
| 数据获取、厂商导出、清洗、面板、描述统计 | `econ-data` |
| Stata 回归生成/运行、表格、IV/DID、排障 | `econ-stata` |
| Word 模板、md→docx、三线表、数值核验 | `econ-paper` |

一次只加载当前阶段需要的子技能；不要让四个技能的全文同时占上下文。

## 1. 路由表

| 用户说 | 先做 | 再加载 |
|---|---|---|
| “帮我写一篇经济学论文” | `intake.md` 的 12 问 | 按阶段 |
| “题目怎么定/有没有新意” | 研究问题与贡献（G0） | `econ-literature` 做缺口检索 |
| “找文献/写综述” | 检索计划 | `econ-literature` |
| “数据怎么洗/缩尾/合并” | 数据体检 | `econ-data` |
| “跑回归/不显著/工具变量” | 识别策略 | `econ-stata` |
| “格式/三线表/数字对不上” | 模板规格 | `econ-paper` |
| “能不能直接下知网 PDF/统计局数据” | 能力边界 | `boundaries.md` |

## 2. 项目脚手架

```bash
python scripts/scaffold_project.py "D:/thesis" --title "论文题目" --author "姓名" \
    --template "D:/学校模板.docx"
python scripts/preflight.py
```

生成的目录：

```
00_admin/        任务书、模板、数据许可
01_literature/   refs.json、references.bib、pdf/、notes/
02_data/raw/     原始导出（只读）
02_data/clean/   panel_clean.csv + clean_log.json + codebook
03_code/         master.do、清洗/回归 do、日志
04_output/       tables/、figures/
05_paper/        paper.md（唯一源）、paper.docx
06_repro/        复现说明、提交包
```

## 3. 六个质量门

### G0 选题与可行性

- [ ] 研究问题一句话说清；
- [ ] 因变量/核心解释变量可测；
- [ ] 数据能拿到（不是“应该能”）；
- [ ] 识别策略有变异来源；
- [ ] 边际贡献相对已有文献可陈述。

不过门就不要开始跑回归。

### G1 文献

- [ ] 检索式/数据库/日期有记录；
- [ ] 核心文献 20–40 篇，含经典与近 5 年；
- [ ] `refs.json` 无 `missing_fields`；
- [ ] 综述按主题组织，缺口具体；
- [ ] 引用格式统一。

### G2 数据

- [ ] 原始文件只读、来源可追溯；
- [ ] 清洗有 `clean_log.json`；
- [ ] 缺失/缩尾/merge 有记录；
- [ ] 面板 `(id, time)` 唯一；
- [ ] 描述统计符合经济常识。

### G3 识别

- [ ] 主设定与识别变异层级匹配；
- [ ] 弱工具/平行趋势/断点/平衡性诊断；
- [ ] 坏控制已排除；
- [ ] 标准误聚类层级合理；
- [ ] 失败/反向结果如实报告。

### G4 结果

- [ ] 基准、稳健性、机制、异质性、内生性齐全；
- [ ] 每张表可追溯到 `results.csv`；
- [ ] N 的构成可解释；
- [ ] 经济显著性有解释；
- [ ] 没有 p-hacking。

### G5 成稿

- [ ] 结构完整（摘要/绪论/综述/设计/结果/结论/参考文献）；
- [ ] 三线表、图表编号、公式编号；
- [ ] 占位符全部渲染；
- [ ] `verify_numbers.py` 无硬错误；
- [ ] 按学校模板排版。

### G6 交付

- [ ] 最终 docx/PDF；
- [ ] 复现包（代码、spec、results.csv、日志、README）；
- [ ] 数据许可/伦理声明；
- [ ] 查重/格式检测；
- [ ] 备份。

## 4. 交接契约

| 上游 → 下游 | 文件 | 下游怎么用 |
|---|---|---|
| 文献 → 论文 | `01_literature/refs.json` | 生成参考文献表、核对正文编号 |
| 数据 → 回归 | `02_data/clean/panel_clean.csv` + `clean_log.json` | 导入、描述统计、回归 |
| 回归 → 论文 | `04_output/results.csv` + `tables.json` | 占位符渲染、表格比对 |
| 回归 → 论文 | `03_code/analysis.log` | 排障/交叉核对 |
| 论文 → 交付 | `05_paper/paper.docx` + `verify.md` | 最终检查 |

## 5. 能力边界（先告诉用户，别让他等）

| 需求 | 能否自动 | 说明 |
|---|---|---|
| 知网检索 | 否 | 无公开 API + 登录；用户导出题录 |
| 知网/万方全文 PDF | 否 | 订阅+版权；用户下载 |
| 国家统计局数据 | 否 | 旧接口 403 Waf UrlACL；用户导出 Excel |
| CSMAR/Wind 数据 | 否 | 登录/客户端；用户导出 |
| OpenAlex/Crossref 检索 | 是 | 免登录，注意额度 |
| OA PDF | 部分 | Unpaywall 需邮箱；出版商可能 403 |
| Stata 回归 | 是 | 需本机 Stata 授权 |
| Word 排版 | 部分 | md→docx 可用；100% 模板还原需人工/OOXML |
| 数值核验 | 是 | 需 `results.csv` |

## 6. 学术诚信

- 不编造文献/数据/结果；
- 不 p-hacking、不选择性报告；
- 缺失值不随意填 0；
- 引用原文、标注数据来源；
- AI 辅助按学校要求声明；
- 不绕过付费墙/不盗用数据库。

详见 `references/integrity.md`。

## 7. 该问用户什么

开始时至少确认：

1. 研究问题与预期贡献；
2. 数据是否已在本地；没有的话，能拿到什么（CSMAR/Wind/统计局/问卷）；
3. 目标（课程论文/本科毕业论文/期刊投稿）与字数；
4. 学校模板/期刊格式与引用风格；
5. Stata 是否可用；
6. 截止时间与当前阶段；
7. 是否有导师/评审的硬性要求；
8. 是否需要复现包/数据保密。

不要一次问 20 个问题；先问最影响可行性的 3–5 个。

## 8. 常见失败模式

| 失败 | 早期信号 | 处理 |
|---|---|---|
| 题目太大 | 数据拿不到、变量测不了 | 缩样本/换识别 |
| 文献堆砌 | 综述无缺口 | 重写为“主题→分歧→缺口” |
| 数据不可复现 | 手工改 Excel | 回 raw，写清洗配置 |
| 识别不成立 | 一阶段 F 极低/平行趋势失败 | 换策略或降级为相关 |
| 表格数字对不上 | 正文与表不一致 | 用 `results.csv` 全量重渲染 |
| 排版返工 | 直接改 docx | 改 md 重新生成 |

## 参考文件

| 文件 | 何时读 |
|---|---|
| `references/intake.md` | 开始新项目、判断可行性、问用户 |
| `references/workflow.md` | 阶段性任务、交付物、时间安排 |
| `references/integrity.md` | 学术规范、AI 声明、数据伦理 |
| `references/boundaries.md` | 用户问“能不能自动……”时的准确答复 |
| `scripts/scaffold_project.py` | 建项目 |
| `scripts/preflight.py` | 环境自检 |
