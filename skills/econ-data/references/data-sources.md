# 数据来源与获取路径

本文件记录“哪些源能自动拿、哪些必须人工导出”，以及论文里如何交代来源与许可。实测时间：2026-12，中国大陆网络。

## 1. 决策树

```
数据在本地？
├─ 是 → data_probe.py 体检 → clean_panel.py
└─ 否 → 是上市公司财务/治理？
        ├─ 是 → CSMAR/Wind 登录导出 → import_exports.py
        └─ 否 → 是宏观/省际？
                ├─ 是 → World Bank 可直接取；NBS 人工导出
                └─ 否 → 问卷/微观库（CFPS/CHARLS/CHIP）申请后本地清洗
```

## 2. 逐源说明

### 2.1 国家统计局（NBS）

**实测**：
- `https://data.stats.gov.cn/` 返回 200，但 HTML 只有 `<div id="app">`，数据由 JS 异步加载；
- 旧接口 `easyquery.htm` 返回 **403**，页面含 `eventID ... reason:UrlACL`，换 UA/Referer/浏览器 headless 仍 403；
- 统计年鉴 `https://www.stats.gov.cn/sj/ndsj/2024/indexch.htm` 可访问，但表体是 **JPG 图片**，不是 HTML 表格。

**可行做法**：
1. 浏览器打开“国家数据”，检索指标（如“国内生产总值”），选择时间/地区；
2. 页面“导出”Excel/CSV；
3. 放到 `02_data/raw/nbs_*.xlsx`；
4. `python scripts/import_exports.py raw.xlsx --format nbs --out clean/nbs.csv`。

**替代**：World Bank 有中国年度 GDP、人口、通胀、FDI、贸易、研发、CO2、城镇化等指标（`fetch_data.py --source wb`）。省际面板 NBS 更全，但仍需人工导出。

**其他合法路径**：各省统计局网站/统计年鉴（人工下载）、国家统计局年度统计公报（HTML，可人工摘录关键数字）、中国统计年鉴（表体为图片，需人工录入）。不要用“网页复制”代替官方导出。

**引用格式**：国家统计局. 指标名称[DB/OL]. 国家数据, 2026-[访问日期]. https://data.stats.gov.cn/.

### 2.2 CSMAR（国泰安）

**实测**：`https://data.csmar.com/` 返回 200，但首屏约 2KB，是 JS 空壳；检索/下载必须登录（高校 IP 或账号）。

**导出步骤**（不同版本菜单略有差异）：
1. 登录 CSMAR → 数据中心；
2. 选择数据库（如“上市公司财务报表”“公司治理”“股票市场交易”）；
3. 选字段、年份、样本（A 股/剔除金融业等）；
4. 导出 Excel（常见“单表”“多表”两种；多表常带第二行中文标签）；
5. 原始文件放 `02_data/raw/csmar_*.xlsx`，**不要手工改**；
6. `import_exports.py --format csmar` 转标准面板。

**注意**：
- 字段名是代码（如 `A001000000`），必须用 codebook 映射成中文含义；
- `Accper` 是统计截止日，转 `year`；
- 缺失常见 `--`；
- 同一字段不同表口径可能不同，merge 前核对单位（元/万元/亿元）。

### 2.3 Wind

**实测**：`https://www.winds.com.cn/` 连接失败（URLError），无网页数据入口；Wind 是终端+付费 API。

**可行做法**：
1. Wind 终端 → 数据浏览器/Excel 插件 → 选指标与时间 → 导出；
2. 或本地 WindPy（需终端授权）：`from WindPy import w; w.start(); w.wsd(...)`；
3. `import_exports.py --format wind` 处理“代码 + 年份宽表”。

**不要**尝试抓 Wind 网页；没有免登录入口。

### 2.4 知网 / 万方 / 维普

检索与全文都需要机构订阅；知网检索页 JS 渲染、无公开 API。**文献题录**用 `econ-literature` 的导出导入流程；**全文 PDF** 由用户登录后人工下载，放到 `01_literature/pdf/`，再用 `pdf_inbox.py` 整理。

### 2.5 World Bank

免登录、稳定。`fetch_data.py --source wb --indicator gdp --countries CHN,USA --start 2000 --end 2024`。

常用指标别名：`gdp`、`gdp_pc`、`gdp_growth`、`pop`、`inflation`、`fdi`、`trade`、`rd`、`co2`、`urban`、`industry`、`services`。也可直接传 WB 指标代码。

### 2.6 FRED

免费但需 API key（https://fredaccount.stlouisfed.org/apikeys）。本机实测 `fredgraph.csv` 超时，`api.stlouisfed.org` 未测通；设置 `FRED_API_KEY` 后试 `--source fred`，不通就换 World Bank。

### 2.7 IMF / OECD / BIS

本次实测：IMF API 403（Access Denied）；OECD SDMX 406（`format` 参数需 `json-structure-2.0.0`）。不作为默认可达源；需要时人工下载或换 World Bank。

### 2.8 微观调查数据

| 数据 | 获取 | 备注 |
|---|---|---|
| CFPS | 北大开放数据平台申请 | 需注册/签承诺书；不能公开再分发 |
| CHARLS | 官网申请 | 同上 |
| CHIP | 社科调查数据平台 | 年份不连续 |
| 中国工业企业数据库 | 需机构/申请 | 1998–2013；口径变化大 |
| 上市公司年报 | 巨潮资讯等公开下载 | PDF；文本分析需另做 |

这些数据都要**本地清洗**；不要把原始微观数据上传到公开仓库。

## 3. 论文中的数据来源写法

样本段至少写清：

1. 数据库名称、版本/访问日期；
2. 样本期间、初始样本量、剔除规则（金融业、ST、IPO 当年、缺失）；
3. 最终样本量与平衡性；
4. 关键变量的口径与单位；
5. 数据许可/伦理（如适用）。

示例：

> 本文以 2010—2023 年 A 股上市公司为样本。财务与治理数据来自 CSMAR 数据库，行业分类采用证监会 2012 年版。剔除金融业、ST 及关键变量缺失样本，最终得到 30,131 个企业—年度观测。为控制极端值，对所有连续变量在 1%/99% 分位缩尾。

## 4. 许可与学术规范

- 商业数据库（Wind/CSMAR）有使用许可，论文与附录按规范标注，不转售/公开原始数据；
- 微观调查数据不公开再分发；复现包只放代码与变量说明；
- 统计局数据是公开数据，仍建议标注来源与访问日期；
- 不使用盗版数据库/破解接口；不绕过付费墙。

## 5. 常见坑

| 坑 | 后果 | 处理 |
|---|---|---|
| 直接从网页复制表格 | 单位/口径错、无法追溯 | 用官方导出 |
| Excel 手工改数后覆盖 raw | 不可复现 | raw 只读，改 clean 脚本 |
| 不同表单位混用（元/万元/亿元） | 系数差 10⁴ | codebook 记单位，统一换算 |
| 股票代码前导零丢失 | merge 全不匹配 | 代码按字符串读 |
| 用“最新一年”数据但论文写固定期间 | 样本不可复现 | 固定访问日期与期间 |
| 省际数据用企业注册地而非经营地 | 口径错 | 明确并做稳健性 |
