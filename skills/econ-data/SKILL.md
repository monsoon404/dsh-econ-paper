---
name: econ-data
description: Use when an empirical economics paper needs data acquired, imported, profiled, merged, or cleaned — CSMAR/Wind/NBS export files, panel construction, missing values, economic bounds, winsorizing, leave-one-out instruments, merge match rates, codebooks. Triggers include 数据清洗, 面板数据, 缩尾, 异常值, 缺失值, 合并, CSMAR, 国泰安, Wind, 国家统计局, 统计局数据, 数据获取, 描述统计.
---

# 数据获取与清洗

目标：把“原始导出 → 可回归面板”做成有审计日志的流水线。**清洗不是把数据改好看，而是把每个处理决定留痕。**

## 0. 三条红线

1. **缺失值不得随意填 0**。“未披露研发费用”≠“研发投入为零”；填 0 会同时扭曲均值和回归系数。区分结构性缺失（该观测本不适用，可填 0 并建虚拟变量）与随机缺失（保留或按方法插值）。拿不准就保留缺失。
2. **缩尾必须在所有 merge 之后**。先缩尾再合并，后并入的极端值会逃过处理；正文却声称“已缩尾”。
3. **异常值先判经济边界，再统计缩尾**。研发费用率 4169379% 是数据错误，应置缺失，不能用缩尾“压”成边界值冒充真实观测。

## 1. 数据源现实（2026-12 实测，中国大陆网络）

| 来源 | 实测 | 可行路径 |
|---|---|---|
| **国家统计局** `data.stats.gov.cn` | 首页 200 但 JS 空壳；旧接口 `easyquery.htm` **403，WAF 规则 UrlACL**；统计年鉴表是 JPG 图片 | 在“国家数据”页面人工检索 → 导出 Excel → `import_exports.py --format nbs`；宏观跨国改用 World Bank |
| **国泰安 CSMAR** `data.csmar.com` | 200 但 JS 空壳，需登录且有**数据库订阅**（无订阅账号 usable=0，单表页显示“无权限”） | ① 有订阅：用户按主题导出 Excel → `import_exports.py --format csmar`；② 无订阅 / 标签页不稳定：经授权门户进镜像，**直接调接口** `scripts/csmar_fetch.py`（见 §11） |
| **Wind** `winds.com.cn` | 连接失败（URLError），无网页数据入口 | Wind 客户端导出，或本地 WindPy（需授权）；`import_exports.py --format wind` |
| **知网 CNKI** | 200 但检索页 JS 渲染，需机构登录 | 文献题录导出 → `econ-literature` 的 `refs_import.py`；全文人工下载 |
| **CNRDS** `cnrds.com` | 个人账号可登录（用户名+密码，无图形验证码）；权限看顶部「已订阅库」。未订阅库可下**试用数据**（限年限，如专利 2018–2020、数字化 2012–2014） | 浏览器进库 → 设时间/全选字段 → 下载 → 添加到下载队列 → 下载列表→图标→.7z；详见 `references/cnrds-access.md` |
| **World Bank** | 200，免登录 | `fetch_data.py --source wb` |
| **FRED** | 实测超时；有免费 key 可用 | `FRED_API_KEY` + `fetch_data.py --source fred` |
| **IMF / OECD** | IMF 403；OECD 406（格式参数） | 不作为默认可达源；需要时人工下载 |
| **OpenAlex / Crossref** | 200，免登录（OpenAlex 有共享日额度） | 文献检索，见 `econ-literature` |

**统一红线**：登录由用户在浏览器人工完成，不索要账号密码，不绕过付费墙/反爬；商业数据库按许可标注来源。

## 2. 流程

```bash
# 0) 环境（pandas/openpyxl/Stata）：先跑 econ-research 技能的 preflight.py

# 1) 体检：只读，不改数据
python scripts/data_probe.py 02_data/raw/panel.xlsx --sheet 回归面板 \
    --key stkcd,year --md 02_data/clean/profile.md --json-out profile.json

# 2) 厂商导出转整洁面板（CSMAR/Wind/NBS）
python scripts/import_exports.py 02_data/raw/csmar.xlsx --format csmar \
    --out 02_data/clean/csmar_panel.csv

# 3) 配置驱动清洗：merge → 派生 → 边界 → 缩尾（顺序固定）
python scripts/clean_panel.py clean_config.json

# 4) 抽查清洗后数据
python scripts/data_probe.py 02_data/clean/panel_clean.csv --key stkcd,year
```

> 本机系统 Python 3.14 没有 pandas/openpyxl；DSH 自带 Python 3.12 有。用带 pandas 的解释器运行，或 `python -m pip install pandas openpyxl`。`data_probe.py` / `clean_panel.py` 会直接提示。

## 3. 厂商导出导入

```bash
python scripts/import_exports.py raw.xlsx --format auto --out tidy.csv
```

- `csmar`：第 1 行英文字段、第 2 行中文标签 → 去掉标签行；`Stkcd/Accper` → `stkcd/date/year`；`--` 转缺失。
- `wind`：`Wind代码` + 年份宽表 → 熔化为 `code,name,year,value`。
- `nbs`：`指标/单位/年份` 宽表 → `indicator,unit,year,value`。
- 同时生成 `*.codebook.csv`：原列名 → 标准名、单位、备注。**不要跳过 codebook**，否则三个月后没人知道 `A001000000` 是什么。

格式细节与坑见 `references/export-formats.md`。

## 4. 体检（data_probe）

输出：行×列、缺失率、唯一值、分位数、重复键、面板平衡度、经济边界超界计数、警告。

重点看：
- 重复 `(id, time)`：merge 前必须去重；
- 缺失 > 30% 的变量：插值会主导结果；
- `max` 远大于 `p99`：先查单位/录入；
- 面板非平衡/有缺口：滞后项会缺；
- 常量列：回归自动剔除。

## 5. 清洗配置（clean_panel）

完整示例见 `assets/clean_config.example.json`。顺序固定为：

```
load → dtypes → merges → derive → leave-one-out IV → filters
     → economic bounds → winsorize → explicit fills → panel audit
```

关键字段：

| 字段 | 作用 |
|---|---|
| `merge[]` | 附表路径、`on`、`how`、`keep`、`drop_duplicates`；报告匹配率 |
| `derive[]` | `df.eval` 表达式，如 `log(Size)` |
| `loo[]` | 同群均值 IV，`(组内和 - 本企业)/(组内数 - 1)` |
| `filters[]` | `df.query` 表达式，记录删除行数 |
| `bounds{}` | 经济边界，超界置缺失（不是缩尾） |
| `winsorize{}` | 变量、`lower/upper` 分位；在 merge 后执行 |
| `fill{}` | 必须写 `reason`，否则脚本拒绝执行 |
| `labels{}` | codebook 的变量含义 |

输出：
- `panel_clean.csv`（UTF-8-SIG，Excel 可直接开）；
- `panel_clean.clean_log.json`：输入哈希、每步行数、缩尾计数、merge 匹配率、面板结构、缺失表；
- `panel_clean.codebook.md`：变量说明 + 处理记录。

## 6. 缺失值政策

| 情形 | 处理 |
|---|---|
| 结构性缺失（未披露、不适用） | 保留缺失；必要时 `fill 0` + 虚拟变量，并写 reason |
| 随机缺失、比例低 | 保留，回归 listwise 删除 |
| 连续平滑变量、随机缺失 | 企业内线性插值 `ipolate`，论文说明变量、比例、方法 |
| 离散/虚拟/政策变量 | 不插值 |
| 缺失 > 30% | 不插值；换测度或放弃变量 |

**禁止**：用均值/中位数填所有缺失后当作真实观测；用 0 填“未披露”；插值后不报告。

## 7. Merge 规则

- 先 `duplicates drop id time`，否则 `m:1` 报 not uniquely matched；
- 键类型不一致（`stkcd` 一处字符串一处数值）会 100% 不匹配；`clean_panel.py` 会转字符串并记录；
- 用 `keep(match master)` / `how="left"` 保留主表全部观测，附表缺失记 missing；
- 明细表先 `collapse` 聚合到 `id-time` 再 merge；
- **记录匹配率**：匹配率过低不一定是错，但论文要交代样本流失；
- merge 后所有变量再做边界/缩尾。

## 8. 面板与工具变量

```stata
xtset stkcd year
xtdescribe
```

同群均值 IV 必须剔除本企业：

```stata
bysort ind2n year: egen imean = mean(service_ratio)
bysort ind2n year: egen in = count(service_ratio)
gen IV_serv = (imean * in - service_ratio) / (in - 1)
```

这类 IV 的识别变异在“行业（省）—年份”层面，回归时不要加企业/行业 FE 吸收它；详见 econ-stata 技能的识别策略参考。

## 9. 清洗后核验

```bash
python scripts/data_probe.py 02_data/clean/panel_clean.csv --key stkcd,year --md clean_audit.md
```

- [ ] 缩尾后 min/max 落在边界内；
- [ ] 关键变量缺失计数合理；
- [ ] `(id, time)` 唯一；
- [ ] 面板覆盖年份与论文一致；
- [ ] 处理组占比合理（政策变量）；
- [ ] codebook 与实际变量一致；
- [ ] `clean_log.json` 记录了每个处理步骤。

## 10. 办不到 / 不要浪费时间

| 事项 | 原因 | 替代 |
|---|---|---|
| 免登录抓 NBS/CSMAR/Wind | WAF/登录/无网页接口 | 人工导出 + `import_exports.py`；CSMAR 无订阅时见 §11 |
| 从统计年鉴 JPG 自动读数 | 图片表格 | 人工录入/OCR（另配） |
| 自动判断“哪个异常值是错的” | 需领域知识 | 先 `list` 具体观测，再决定置缺失/保留 |
| 自动选插值方法并保证无偏 | 缺失机制不可检验 | 保留缺失 + 稳健性对比 |
| 在 Excel 里手工改数后覆盖 raw | 不可追溯 | 改配置/代码，重新生成 clean |

## 11. CSMAR 直采（无机构订阅 / 页面不稳定时）

学校没有 CSMAR 订阅、或网页标签页频繁自关时，走“授权门户镜像 + 直接调接口”：

- 门户 → 经济金融库 → 国泰安数据 → 任选入口，得到镜像站（如 `http://datat.hd11.kstgg.com`）；
- 从浏览器拿 `Token` / `signCode` / Cookie 放进环境变量（**不要写进代码**）；
- 先 `python scripts/csmar_fetch.py --dbs 3` 看权限（`useable`），再 `--tree 37` 找表 id、`--fields 224` 看字段，
  最后 `--download 224 --field-list "证券代码,统计截止日期,资产总计" --start 2009-01-01 --end 2024-12-31 --cond "Typrep=A"`。

三条最容易踩的：**条件里的 `Accper LIKE` 后端不执行 → 本地按 `12-31` 筛**；
**文件下载不能带 Referer（否则 403）**；**filehost 单连接 ~10KB/s → 用脚本内并行分块**。
完整表 id 清单、坑与验证方法见 `references/csmar-api-access.md`。

## 12. CNRDS 采集（已订阅库 / 试用库）

- 登录后先看顶部「已订阅库」：带「订阅截止时间」的是正式库；温馨提示写「试用截止时间」的只给试用数据（**有年份限制**，如 CIRD 2018–2020、CDTD 2012–2014）。
- 流程：数据库页 → 时间（`#customTime`、`#startDate/#enddate`）、代码（默认全部）、字段「全选」→ `button.downloadButton`「下载」→「添加到下载队列」→ `#downList_modal` 里「压缩完成」后点行内 `i.icon-download-alt` 下载 `.7z` → `tar -xf` 解包。
- 坑：**改 hash 不重挂载组件**（换库必须 reload）；隐藏的「继续下载」要 `offsetParent!==null` 过滤；下载列表计数不刷新；xlsx 前两行是英文代码+中文标签。
- CNRDS 机构持股（IORD）与原面板 CSMAR 口径 `Inst` 相关仅 ~0.72，不能精确复现。
- 完整步骤、字段速查与坑见 `references/cnrds-access.md`。

## 参考文件

| 文件 | 何时读 |
|---|---|
| `references/data-sources.md` | 找数据、写数据来源与许可、导出步骤 |
| `references/vendor-export-guide.md` | CSMAR/Wind/NBS/CNKI 页面怎么点、卡住时怎么问 |
| `references/cleaning-protocol.md` | 变量边界、缩尾、缺失、merge、面板的详细规则 |
| `references/export-formats.md` | CSMAR/Wind/NBS 文件长什么样、字段怎么映射 |
| `references/csmar-api-access.md` | CSMAR 无订阅/页面不稳时的直采：鉴权、接口链、表 id、坑 |
| `references/cnrds-access.md` | CNRDS 登录、订阅/试用识别、下载队列、7z 解包、坑 |
| `assets/clean_config.example.json` | 清洗配置模板 |
| `assets/clean_panel.do` | 纯 Stata 清洗模板（不用 Python 时） |
| `scripts/*.py` | 体检、导入、清洗、抓数；`csmar_fetch.py` 为 CSMAR 接口采集 |
