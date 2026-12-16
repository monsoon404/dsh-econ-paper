# CSMAR（国泰安）无机构订阅时的数据采集：镜像入口 + 直接调接口

> 2026-12 实测，Windows 本机。适用于：**学校/机构没有 CSMAR 订阅**，但用户通过授权入口
> （例如“小文图书馆”一类付费会员门户 → 经济金融库 → 国泰安数据）能进入 CSMAR 镜像站；
> 或 CSMAR 网页版标签页不稳定、需要可重复、可脚本化的采集方式。
>
> **合规边界**：只使用用户自己付费/授权的入口；不绕过付费墙、不共享账号；
> Cookie/Token 属会话凭证，逐次获取，**不要写进代码或提交到仓库**，用环境变量传。

## 0. 两条路线（2026-12-15 实测）

| 路线 | 站点 | 实测结果 |
|---|---|---|
| 官方站 `https://data.csmar.com/` | 需要账号**有数据库订阅**。学校邮箱账号能登录，但 `getDatabaseList` 里 **usable 全为 0**，单表查询显示“资产负债表 — 无权限”，**下载不到任何数据** | 页面稳定，不关标签页；但**无权限就无法下载** |
| 授权门户镜像 `http://<mirror>.kstgg.com/`（由会员门户跳转，如 HD 入口 `http://datat.hd11.kstgg.com/`） | 镜像**已自动登录** CSMAR，可正常单表查询与下载 | **标签页频繁自关**（每次操作后可能消失），**不要依赖 UI**，直接调接口 |

结论：**没有数据库订阅时，走镜像站 + 直接调接口**（见 `scripts/csmar_fetch.py`）。

## 1. 如何拿到会话参数

在浏览器打开镜像站后（会员门户 → 资源列表 → 经济金融库 → 国泰安数据 → 任选入口），
用开发者工具或 CDP 取三样东西，填到环境变量：

| 变量 | 含义 | 从哪里拿 |
|---|---|---|
| `CSMAR_BASE` | 镜像站根 URL | 地址栏，如 `http://datat.hd11.kstgg.com` |
| `CSMAR_TOKEN` | 请求头 `Token` | 任一条 `/api/csmar-main/...` 请求头；或镜像页 `localStorage.Token` |
| `CSMAR_SIGNCODE` | 请求头 `signCode` | 同一请求头；或 cookie `signCode` |
| `CSMAR_COOKIE` | Cookie 串 | 至少含登录会话 cookie（如 `ddhgguuy_session=...`；多域名时连同 `U`、`D`） |
| `CSMAR_FILEHOST` | 文件下载域名 | 镜像 `config.js` 的 `filehost`，如 `http://file.hd11.kstgg.com/`（**不能带 Referer**，见坑 4） |

调用时必须带齐请求头：`Token`、`Lang`（`zh` 或 `0`）、`belong: 0`、`signCode`。
**缺 Token 会返回 `{"code":-3004,"msg":"账号已下线，请重新登录"}`。**

```bash
set CSMAR_BASE=http://datat.hd11.kstgg.com
set CSMAR_TOKEN=xxxxxxxx
set CSMAR_SIGNCODE=xxxxxxxx
set CSMAR_COOKIE=ddhgguuy_session=...
set CSMAR_FILEHOST=http://file.hd11.kstgg.com/
```

（官方 `data.csmar.com` 也能用同一脚本，只需把 BASE 换成官方地址、FILEHOST 换成其 `config.js` 中的值；
但官方站没有订阅一样查得到表、**下载不了**——权限检查见坑 8。）

## 2. 采集流程（已封装进 `scripts/csmar_fetch.py`）

```
saveOutline（提交查询：表 id + 字段 id + 时间 + 条件）
  → singleData/pack（生成打包任务）
  → userCenter/getRecordList（轮询该 outlineId 的记录，status=1 即就绪）
  → userCenter/recordDownload/{recordId}（拿 filePath、specFileName）
  → http://filehost/<filePath>?attname=...zip（分块并行下载）
  → 解包：zip 内含 `Copyright notice.pdf`、`<表名>[DES][xlsx].txt`、`<表名>.xlsx`
```

常用命令：

```bash
# 0) 查权限：某系列各数据库 usable 状态
python scripts/csmar_fetch.py --dbs 3

# 1) 查某数据库里的表 id（如财务报表 databaseId=37）
python scripts/csmar_fetch.py --tree 37
#    → 资产负债表 224 / 利润表 225 / 现金流量表(直接法) 226 …

# 2) 查某表的字段（看中文名，挑字段）
python scripts/csmar_fetch.py --fields 224

# 3) 下载（字段用中文名，脚本映射成字段 id）
python scripts/csmar_fetch.py --download 224 \
    --fields "证券代码,统计截止日期,报表类型,资产总计,固定资产净额,无形资产净额" \
    --start 2009-01-01 --end 2024-12-31 \
    --cond "Typrep=A" --out raw --tag 资产负债表
```

## 3. 常用表 id（本次实测，公司研究系列）

| 数据库 id | 数据库 | 表 id | 表名 | 备注 |
|---|---|---|---|---|
| 37 | 财务报表 | 224 | 资产负债表 | 154 字段；`A001000000`=资产总计、`A001212000`=固定资产净额、`A001121000`=其他应收款净额 |
| 37 | 财务报表 | 225 | 利润表 | 81 字段；`B001101000`=营业收入、`B001210000`=管理费用、`B001201000`=营业成本、`B001209000`=销售费用、`B001216000`=研发费用、`B001211000`=财务费用 |
| 37 | 财务报表 | 226 | 现金流量表(直接法) | 72 字段；`C001001000`=销售商品收到的现金、`C001014000`=购买商品支付现金、`C001020000`=支付给职工现金、`C001000000`=经营活动现金流量净额 |
| 118 | 财务指标分析 | 282–292 | 偿债/披露/比率/经营/盈利/现金流/风险/发展/每股/相对价值/股利 | 相对价值里可找 TobinQ 类指标 |
| 14 | 治理结构 | 365 | 治理综合信息文件 | **员工人数**、董事长与总经理兼任情况、董事长/总经理持股比例、股东总数 |
| 14 | 治理结构 | 7385 | 高管人数、持股及薪酬情况表 | 董事人数、独立董事人数、监事人数、监管层持股数量 |
| 14 | 治理结构 | 380 | 股本结构文件 | 总股数、已流通股份、A 股流通股数、监管层持股数 |
| 14 | 治理结构 | 361 | 十大股东股权集中文件 | 股权集中指标1(%)（第一大股东持股）、H 指数、Herfindahl_10 |
| 40 | 股东 | 351/352/354/363 | 股东情况/十大股东/十大流通股东/股本结构 | 可做机构持股的近似 |
| 33 | 财务报表附注 | 268 | 营业收入、营业成本 | 分部口径：**分部标准 / 分部项目 / 收入金额 / 收入比例**（~320 万行，业务构成 service_ratio 的来源） |
| 33 | 财务报表附注 | 6828 | 研发费用 | 项目、本期/上期发生额 |
| 33 | 财务报表附注 | 279 | 前五大客户、供应商情况表 | top5 / sup5 的来源 |
| 140 | 股权性质 | 473 | 中国上市公司股权性质文件 | 股权性质编码、实际控制人性质、第一大股东持股比例、前十大股东持股比例 |
| 176 | 上市公司基本信息 | 561 | 上市公司基本信息年度表 | 行业代码C、行业名称C、注册省份、所属城市、首次上市日期、公司成立日期、上市状态 |
| 176 | 上市公司基本信息 | 7057 | 上市公司人员结构表 | 员工人数结构（长表，989k 行） |

字段/表名以 `--fields`、`--tree` 的实时返回为准，上表仅为名字速查。

## 4. 踩过的坑（按重要性）

1. **镜像页频繁关闭**：镜像页每次操作后可能被关闭（工作轮次里多次出现）。**不要依赖 UI 的“下一步”**，
   打开镜像站拿到令牌后，所有查询/下载都在脚本里做。
2. **`Accper` 的 LIKE 条件被忽略**：`{"field":"Accper","character":"6","condition":"%12-31"}`
   能写进 `getOutline.filterCondition`（显示 `[Accper] LIKE '%%12-31%'`），但**后端不执行**，
   返回的仍是季报（甚至含 `01-01` 这类行）。**一定要在本地按 `Accper` 以 `12-31` 结尾筛选**。
3. **`singleData/pack` 的 `data` 返回 null 是正常的**：不要以为失败；用 `getRecordList`
   找 `outlineId` 对应的记录，`status` 编码：`0` 失败、`1` 成功、`2` 处理中、`3` 排队；
   记录里 `fileSize` 出现即差不多好了。
4. **文件下载的 Referer 陷阱**：`filehost` 若带 `Referer: http://datat.hd11.kstgg.com/...`
   会 **403**；不带 Referer 才会 200。且需要带登录会话 cookie（如 `ddhgguuy_session`），
   否则返回 420 字节的“错误提示”页（“看到这个提示，只要在这个页面刷新一下就行”）。
   文件 URL：`FILEHOST + filePath + "?attname=" + encodeURIComponent(specFileName) + ".zip"`。
5. **单连接限速 ~10 KB/s**：大表（40–50MB 的 zip）用**Range 分块并行**（8–12 路）可到
   160–230 KB/s。`csmar_fetch.py` 已内置（2MB 分块、12 线程）。
6. **头三行不是数据**：CSMAR 导出的 xlsx 第一行是英文字段名、第二行中文标签、第三行单位；
   用 `pd.read_excel(header=None)` 后 `row0` 当列名、丢掉 1–2 行。
   字段显示为 `Stkcd/Accper/Typrep`（资产负债表）；时间字段在各表不同
   （利润表/现金流量表同为 `Accper`；`CG_*` 用 `Reptdt`；`EN_*` 用 `EndDate`；`STK_*` 用 `EndDate`）。
7. **字段/报表条件**：取合并报表用 `conditionDtos=[{"field":"Typrep","character":"4","condition":"A"}]`；
   `character` 语义：`0 >`、`1 >=`、`2 <`、`3 <=`、`4 =`、`5 !=`、`6 LIKE`、`7 NOT LIKE`、`8 IS NULL`、`9 IS NOT NULL`。
   下载日期区间写进 `startTime/endTime`（`YYYY-MM-DD`），不要把时间条件塞进 `conditionDtos`。
8. **权限自查**：`getDatabaseList/{seriesId}/-1` → `databaseList[].useable`；
   实测未订阅的账号（学校邮箱注册）所有 series **usable=0**，单表查询页面显示“XX — 无权限”。
   本机某会员门户账号的权限：财务报表(37)、财务指标分析(118)、治理结构(14)、股东(40)、
   财务报表附注(33)、股权性质(140)、上市公司基本信息(176)可用；
   **上市公司研发创新(144)、机构投资者(101)、内部控制(102)、社会责任(103)、内部人交易(104)、
   对外担保(96)、对外投资(105)等不可用** → RD/专利/机构持股要换源（CNRDS、公开年报 PDF、专利局）。
9. **账号只能一处登录**：登录时若提示“你的账号已经在另外一个地点登录，是否确定登录？”，
   点“是”会把别处会话踢下线。别在自动化里反复登录。
10. **每日下载次数上限**：页面会提示“单表查询下载次数已达到今日上限，请明天再试”。
    每次 saveOutline+pack 生成一条“下载记录”，对同一记录可用 `recordDownload` 反复取路径，
    不要重复提交相同查询。
11. **`getObsolete` 之类的无效端点**：官方站与镜像的接口路径一致（`/api/csmar-main/...`），
    但**接口返回 `-3004 账号已下线` 通常不是登录问题**，而是请求头没带全（见 §1）。
12. **`version` 参数**：镜像 URL 常有 `?t=时间戳` 缓存参数，脚本里不需要带。

## 5. 数据核对经验（本次）

用 CSMAR 重采的年报数据核对原面板：`Size = ln(资产总计)` 与原 `Size` 相关系数 0.9991、
中位绝对差 0.0000（p90 也 0.0000），`Lev` 相关 0.99966，匹配率 98.2% —— 说明“自采 CSMAR”
与本项目原面板是同一口径。**凡是重采，都做这个对照；对不上先查报表类型、单位（元/万元）、
合并/母公司口径、重述年份。**

## 6. 相关脚本

| 脚本 | 作用 |
|---|---|
| `scripts/csmar_fetch.py` | 权限查询、表/字段查询、下载（saveOutline→pack→轮询→并行取文件→解包） |
| `scripts/import_exports.py --format csmar` | 把导出的 xlsx/csv 转整洁面板（去中文表头、改列名） |
| `scripts/clean_panel.py` | merge → 衍生 → 边界 → 缩尾 的清洗配置 |

> 本机系统 Python 3.14 没有 pandas/openpyxl；用 DSH 自带 Python（有 pandas）。脚本只用了标准库，
> 下载阶段不需要第三方包。
