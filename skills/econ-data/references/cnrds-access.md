# CNRDS（中国研究数据服务平台）采集经验 —— 2026-12-16 实测

> 适用：需要 CNRDS 上的变量（如机构投资者持股、公司治理细节、财务附注明细等）。
> 合规边界：只用用户自己的账号；不共享、不绕过付费墙；账号密码不要写进文件。

## 1. 登录

- 入口 `https://www.cnrds.com/` → 自动跳 `/Home/Login`
- 页面有两个登录方式 tab：「密码登录 / 验证码登录」和「个人登录 / 学校登录」。
  本次实测：**个人登录**，用户名 + 密码，**无图形验证码**。
- 登录后常弹提示 **「该账号存在异常，为了不影响您的使用，请勿频繁操作！」** → 点「确定」即可。
- 用浏览器自动化时：`#username` / `#password` 是输入框；「个人登录」按钮在 `#fm1` 里，
  `onclick="saveCookie();"`。用原生 setter 填值并 dispatch `input/change`，再 `.click()`。

## 2. 权限自查（重要）

- 顶部「已订阅库」弹窗列出**订阅数据库 + 订阅截止日期**（如 2027-05-14）。
- 没有订阅的库：打开数据库页面时「温馨提示」里写的是**「试用截止时间」**而不是「订阅截止时间」；
  点「下载」→「添加到下载队列」后会弹窗：
  **「您好，贵校/贵院还未订阅该数据库的正式数据，目前只能下载试用数据…」** → 点可见的「继续下载」。
- **试用数据有年份限制**（每个库不同），实测：
  - 创新专利研究 **CIRD**：试用数据只到 **2018–2020**（3 年），不能覆盖 2009–2024。
  - 数字化转型 **CDTD**：页面明写试用范围为 **2012–2014**。
  - 不要假设「试用=全量」，下载后先查 `Year/会计年度` 的分布。
- 一个只订阅基础库的账号于 2026-12-16 显示的订阅库（29 个，截止 2027-05-14）：
  股价研究 CNSP、股票异常交易 CAST、特殊处理股票 CSTS、融资融券 CMTD、IPO综合 CIPO、增发与配股 CSEO、
  业绩预告 CEPD、财务报告披露时间 FRDT、财务报表 CNFS、财务报表附注 NFSD、财务指标 CNFI、盈利预测 CEFD、
  宏观经济(年度) MACRO / (季度) MACROQ / (月度) MACROM、区域经济研究 CRED、债券研究 BOND、
  公司基本信息 CBID、公司治理 CCGD、审计意见与费用 AUDIT、管理层变更 MTDB、公司与高管违规 VPCE、
  高管薪酬与激励 ECEI、关联交易 CRTD、股权研究 CERD、**机构投资者持股 IORD**、股利分红 CCDD、诉讼仲裁 CLAD、内部人交易 CITD。
  （即：基础库里的金融/治理/财务类齐全；**专利、研发创新、数字化转型等公司特色库是试用**）

## 3. 下载流程（浏览器内操作，页面是 Vue SPA）

1. 进入数据库：`https://www.cnrds.com/Home/Index#/BaseDatabase/DB/<库代码>`（如 IORD、CIRD），
   再点某张表（如 机构持股、上市公司专利申请情况）。URL 会变成 `…/DB/IORD/ViewName/<表名>`。
2. **时间设置**：radio `#nolimit`（时间不限）/ `#customTime`（自定义）。
   选自定义后填 `#startDate`、`#enddate`（格式 `2009-01-01`，页面会规整成 `2009-1-1`）。
3. **代码设置**：默认 `#allStockCode` 全部代码（其他：`#selectStockCode`、`#stockCodeInput` 上传文件）。
4. **字段设置**：`button` 文本「全选」把全部字段移入「已选」（再点「删除全部」可清空）。
   待选/已选是两个 `.field-select-fieldlist` 列表。
5. **格式设置**：默认 `#XlsxFile`（Excel2007）。
6. 点 `button.downloadButton`「下载」→ 页面出现确认面板（显示字段代码、输出类型）
   → 点 **「添加到下载队列」**。
7. 触发 `POST /Home/ExportFile`（JSON body，`cmm.ColNames` 是字段代码数组），
   随后 `GET /Home/getDownloadResult?ts=<毫秒>`。
8. **下载列表**在 `#downList_modal`：每行有 下载时间/路径/进度/情况/下载图标。
   进度「压缩完成」后，点该行 `i.icon-download-alt` → 浏览器从
   `cnrds-file.oss-cn-shanghai.aliyuncs.com/.../<文件名>.7z?Expires=...&OSSAccessKeyId=...&Signature=...`
   下载 **.7z**（阿里云 OSS 签名 URL，约 1 小时有效）。
   - 页面顶部的「下载列表 N」计数可能不刷新（一直 0），以弹窗内容为准。
   - `getDownloadResult` 返回 `finishedDownloadRecords`（含 URL）与 `notFinishedDownloadRecords`（队列中）。
     队列响应可能滞后于弹窗状态。
9. **解压**：Windows 自带 `tar`（bsdtar）可直接解 7z：`tar -xf xxx.7z`。
   包内：`<表>.xlsx`、`<表>_字段说明.txt`（形如 `SCode[股票代码]-…` 一行一字段）、`版权声明与数据来源说明.pdf`。
10. **xlsx 结构**：与 CSMAR 同款「前两行表头」——第 1 行英文字段代码、第 2 行中文标签，数据从第 3 行起。
    读法：`df = pd.read_excel(f)` 直接用英文列名；或 `header=None` 后自己设定列名。
    中文标签行保留时注意删掉（`df = df[df.iloc[:,0].astype(str) != '股票代码']` 之类）。

## 4. 踩过的坑

1. **改 hash 不会重新挂载 Vue 组件**。在同一标签页里把 `location.hash` 从 IORD 改到 CIRD，
   页面文字会变成 CIRD，但导出请求体里仍是 **IORD 的字段**（`ExportFile` 的 ColNames 没变）。
   → 换库时**必须 `location.reload()`**，再选字段/时间。
2. **隐藏的「继续下载」按钮**：试用提示弹窗里有多个 `button.continue_button`，只有一个是可见的。
   用 `offsetParent !== null` 过滤出可见的再点；点错隐藏按钮等于没点。
3. **试用提示需要点两轮**：第一次「继续下载」后可能不会立刻出现任务；
   再点一次「下载 → 添加到下载队列」，队列里才会出现新任务（实测 CIRD 如此）。
4. **刷新后字段选择会重置**；时间/字段/格式都要重新设。
5. **「下载列表」计数不同步**（一直显示 0）。用 `#downList_modal.innerText` 看真实任务列表。
6. **CNRDS 网页可能弹「账号存在异常，请勿频繁操作」**：别狂点；按正常节奏操作即可。
7. **登录 cookie 过期**（长时间后）→ 重新登录即可；本页流程无需验证码。
8. **题目给的账号不是「全订阅」**：机构投资者持股 IORD 有正式数据，而创新专利研究 CIRD 仅试用（2018–2020）。
   先看「已订阅库」再规划变量。
9. **CNRDS 的机构持股口径 ≠ CSMAR 的原面板 `Inst`**：把 6 类机构（基金/券商/保险/社保/QFII/其他）
   的「占流通 A 股比例」相加，与原面板 `Inst`（0–1 的小数）相关系数约 **0.716**，
   均值 34.5% vs 41.2%。**不能用来精确复现**原论文的 Inst，只能当作替代/稳健性来源。
10. **7z 是压缩包不是 xlsx**：不要直接 `pd.read_excel(.7z)`；用 `tar -xf`。

## 5. 字段速查：机构投资者持股 IORD（表「机构持股」）

`SCode`（股票代码）、`CoName`（公司简称）、`Date`（统计日期，年报为 12-31）、
`TlShrN`（公司总股本，股）、`TlCShrN`（公司流通股股本，股）、
`FShrhN`/`FTShrN`/`FCSRt`/`FPosnMV`（基金：家数/持股合计/占流通A股比例%/持仓市值）、
`B*`（券商）、`I*`（保险公司）、`S*`（社保基金）、`QFII*`（QFII）、`O*`（其他机构）。
实测 2009–2024 年报 54,431 行（公司-年），字段 29 个（含代码/简称/日期）。
引用要求（页面提示）：**数据来源于中国研究数据服务平台（CNRDS）机构投资者持股（IORD）**。

## 6. 自动化提示

- 该站是 SPA，直接用页面上下文 fetch 需带 cookie（登录态）；用 Playwright/ego 的点击更稳。
- 若要在页面里监听请求（找 `ExportFile` body 或 `getDownloadResult` URL）：
  在页面里包一层 `XMLHttpRequest.prototype.open/send` 和 `fetch` 存到 `window.__reqs`（只存 URL/body）。
- 下载文件可用 `ego_download` 工具的 `triggerScript` 触发 `#downList_modal` 里对应行的下载图标：
  `document.querySelector('#downList_modal ... .icon-download-alt').click()`，它会拿到保存路径。
- 可用 PowerShell `Invoke-WebRequest`/`urllib` 直接请求 `getDownloadResult`（带同名 cookie）拿 URL，
  但 OSS 签名 URL 过期快，取到后尽快下载。
