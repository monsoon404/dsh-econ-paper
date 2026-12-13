# 来源、访问与许可

## 1. 能力矩阵（2026-12 实测）

| 来源 | 自动检索 | 自动取全文 | 需要登录 | 结论 |
|---|---|---|---|---|
| OpenAlex | 是 | 仅 OA 链接 | 否 | 主检索源 |
| Crossref | 是 | 仅 OA 链接 | 否 | DOI/英文备源 |
| Semantic Scholar | 有限（429） | 仅 OA | 可选 key | 非必要不用 |
| Unpaywall | 按 DOI | 是（OA） | 需邮箱 | OA 首选 |
| arXiv | 是 | 是 | 否 | 预印本 |
| 知网 CNKI | 否 | 否 | 是 | 导出题录 + 人工全文 |
| 万方/维普 | 否 | 否 | 是 | 导出题录 + 人工全文 |
| Web of Science | 否 | 否 | 是 | 导出 RIS/EndNote |
| Scopus | 否 | 否 | 是 | 导出 RIS |
| Google Scholar | 否（反爬） | 否 | 否 | 仅人工查被引 |

## 2. 知网导出步骤

1. 机构登录（学校 IP/账号），进入知网；
2. 高级检索，输入检索式，筛选年份/来源；
3. 勾选目标文献（可批量）；
4. 点击“导出/参考文献”：
   - **参考文献**：纯文本 GB/T 格式（`[1] 作者. 题名[J]. ...`）；
   - **EndNote**：`.enw`；
   - **RefWorks**：带标签文本；
   - **RIS**：部分版本提供；
5. 下载文件 → `refs_import.py`；
6. 需要全文的，逐篇下载 PDF（机构订阅），放 `pdf/`。

**不要**：
- 把知网页面复制成文本让脚本“解析”——格式不稳定；
- 用搜索结果摘要当全文；
- 把账号密码写进脚本/对话。

## 3. 万方/维普/WoS/Scopus

类似：登录 → 检索 → 导出 RIS/EndNote/RefWorks → `refs_import.py`。WoS 导出时勾选“作者、标题、来源、卷期页、DOI、摘要”。

## 4. 开放获取（OA）

### 4.1 什么是 OA

- **Gold**：出版商直接开放（如 MDPI、PLOS）；
- **Green**：作者自存档/机构仓库（如 arXiv、RePEc、大学仓库）；
- **Hybrid**：订阅期刊中单篇开放；
- **Bronze**：出版商网站免费但无明确许可。

`fetch_oa.py` 只下载有明确 OA 链接的版本，并记录 license；不下载“看起来能下”的付费内容。

### 4.2 Unpaywall

- API：`https://api.unpaywall.org/v2/{doi}?email=...`；
- 必须用真实邮箱（`example.com` 会被 422 拒绝）；
- 返回 `best_oa_location`、`oa_locations`、`host_type`、`version`、`license`；
- 设 `UNPAYWALL_EMAIL` 或 `--email`。

### 4.3 arXiv

- `10.48550/arXiv.xxxx` 形式 DOI 可直接推出 PDF；
- 预印本可能未 peer review，引用时标注版本/年份；
- 下载慢是常态，`--timeout` 放宽，失败就浏览器。

### 4.4 出版商反爬

MDPI 等可能对脚本返回 403。处理：
- 浏览器打开下载；
- 放 `pdf/`；
- `pdf_inbox.py` 整理。
不要反复重试/换代理硬刚。

## 5. 人工下载 PDF 的整理

```bash
python scripts/pdf_inbox.py pdf --refs refs.json          # 预览
python scripts/pdf_inbox.py pdf --refs refs.json --apply  # 改名
```

- SHA-256 去重；
- 读 PDF Info/XMP（Title/Author/DOI）；
- 按 DOI/标题相似度匹配 `refs.json`；
- 匹配不到不强行改名；
- 写 `pdf_manifest.csv`。

CNKI PDF 常见问题：无 XMP、Info 为空、文件名是下载编号。此时：
- 用文件名含标题的命名习惯；
- 或在 `pdf_manifest.csv` 手工填 `ref_id`；
- 不要凭 PDF 内容“猜”DOI。

## 6. 许可与引用

| 类型 | 允许 | 不允许 |
|---|---|---|
| 商业数据库（CSMAR/Wind） | 按订阅许可分析、引用 | 转售、公开原始数据 |
| 微观调查（CFPS/CHARLS） | 申请后研究使用 | 再分发原始数据 |
| OA 论文 | 按 license 使用（CC BY 等） | 去掉 license/篡改 |
| 预印本 | 引用并标注版本 | 当成正式发表 |
| 付费论文 | 机构订阅/馆际互借 | Sci-Hub、绕过付费墙 |

论文中标注数据/文献来源；复现包只放代码、变量说明与可公开数据。

## 7. 检索失败怎么办

| 失败 | 处理 |
|---|---|
| OpenAlex 403（额度） | 设 key；或 `--source crossref` |
| Crossref 超时 | 重试；换网络；减少 limit |
| S2 429 | 不用；或申请 key |
| Unpaywall 422 | 换真实邮箱 |
| OA 下载 403 | 浏览器下载 |
| 知网无法登录 | 用学校 VPN/图书馆；问导师 |
| 找不到全文 | 标“未获取全文”，引用题录并说明 |

## 8. 合法全文替代路径（CNKI 下不到时）

CNKI 全文下不到，通常不是技术问题，而是订阅/许可问题。按顺序尝试：

1. **机构图书馆**：学校已购的知网/万方/WoS 子库；用校园网/VPN 登录后下载；
2. **馆际互借/文献传递**：CALIS、CASHL、NSTL（国家科技图书文献中心）；
3. **国家哲学社会科学文献中心**（ncpssd.org）：注册后可下载部分中文社科文献（需登录，未实测 API）；
4. **作者主页/机构仓库**：ResearchGate、SSRN、NBER、RePEc、大学 IR；
5. **预印本/工作论文版**：引用时标注版本；
6. **图书章节**：图书馆扫描/借阅，按合理使用；
7. 实在拿不到：标“未获取全文”，只引用题录与摘要，**不要**假装读过全文。

不要使用 Sci-Hub、破解数据库、共享账号；这些既不稳定也有法律/学术风险。

## 9. 引用来源的写法

- 数据库：名称、版本/访问日期、URL；
- 软件：Stata 版本、命令包版本；
- 预印本：标注 working paper/预印本；
- 翻译/再版：注明原版与译本。
