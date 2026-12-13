---
name: econ-literature
description: Use when an economics paper needs literature searched, bibliographic records imported from CNKI/EndNote/RIS/BibTeX, citations formatted (GB/T 7714, APA, Chicago, AEA), open-access PDFs fetched, or a literature review organized. Triggers include 文献检索, 文献综述, 参考文献, 引用格式, 知网, CNKI, 万方, DOI, BibTeX, 开放获取, OA, 题录, 被引.
---

# 文献检索与整理

目标：**题录可溯源、引用不编造、全文获取合法**。能自动的（开放接口、导出解析、OA 下载、格式化）全部自动；不能自动的（知网检索、订阅全文）明确交给用户，不假装成功。

## 0. 四条红线

1. **绝不编造文献**。作者、年份、期刊、卷期页、DOI 必须来自真实检索/导出；不确定就标“待核实”，不得凭记忆补全。
2. **不以搜索摘要替代原文核对**。OpenAlex/Crossref 题录可能缺项或有误；关键文献回原库核对。
3. **登录由用户人工完成**。知网/WoS/Scopus 用机构账号，在浏览器人工登录；不索要账号密码，不绕过付费墙。
4. **引用格式按目标期刊/学校要求**。GB/T 7714、APA、Chicago、AEA 不同；先确认再排版，不默认一种套所有论文。

## 1. 流程

```bash
# 1) 免登录检索（OpenAlex 主源，Crossref 备源）
python scripts/lit_search.py "服务型制造 全要素生产率" --limit 8 --json refs.json

# 2) 知网/万方题录：用户在网站导出，脚本解析
python scripts/refs_import.py cnki_export.txt --out refs.json --bib refs.bib --ris refs.ris

# 3) 开放获取 PDF（需要 Unpaywall 邮箱；只下 OA）
#    邮箱已写入 ~/.dsh/econ-skills.json；也可 --email 或环境变量
python scripts/fetch_oa.py refs.json --outdir pdf --update-refs

# 4) 人工下载的 CNKI PDF：去重/改名/关联
python scripts/pdf_inbox.py pdf --refs refs.json --apply --update-refs

# 5) 生成最终引用
python scripts/cite_format.py refs.json --style gbt7714 --sort author
```

## 2. 来源现实（2026-12 实测）

| 来源 | 实测 | 用法 |
|---|---|---|
| **OpenAlex** | 200；无 key 时共享每日额度（响应里有提示） | `lit_search.py` 主源；可设 `OPENALEX_API_KEY` |
| **Crossref** | 200，免登录 | 备源/DOI 权威；建议设 `CROSSREF_MAILTO` |
| **Semantic Scholar** | 429（限流） | 仅 `--source s2`；有 key 再说 |
| **知网 CNKI** | 200 但检索页 JS 渲染、无公开 API、需登录 | 用户导出题录 → `refs_import.py`；全文人工下载 |
| **万方/维普** | 需订阅，无开放 API | 同知网 |
| **Web of Science / Scopus** | 需订阅 | 用户导出（RIS/EndNote） |
| **Unpaywall** | 需要真实邮箱；`example.com` 会被 422 拒绝 | 配置 `~/.dsh/econ-skills.json` 的 `email`，或 `--email`/环境变量 |
| **arXiv** | API 200；PDF 可下但较慢 | `fetch_oa.py` 对 `10.48550/arXiv.*` 直连 |
| **MDPI 等出版商** | 可能 403（反爬） | 失败就浏览器下载，不硬刚 |

**不要**尝试：知网检索接口、知网 PDF 直链、Sci-Hub、绕过订阅。这些既不稳定也不合规。

## 3. 检索策略

### 3.1 拆概念

以“服务型制造 → 企业 TFP”为例：

| 概念 | 中文 | 英文 |
|---|---|---|
| 核心自变量 | 服务型制造、制造业服务化、服务化 | servitization, service-oriented manufacturing |
| 因变量 | 全要素生产率、TFP、生产效率 | total factor productivity, TFP |
| 机制 | 融资约束、数字化转型、创新 | financing constraints, digital transformation, innovation |
| 方法 | 工具变量、固定效应、DID | instrumental variable, fixed effects, difference-in-differences |

### 3.2 检索式

知网高级检索：

```
主题 = (服务型制造 + 制造业服务化 + 服务化) AND 主题 = (全要素生产率 + TFP)
```

WoS：

```
TS=(servitization OR "service-oriented manufacturing") AND TS=("total factor productivity" OR TFP)
```

- `+`/`OR` 扩大召回；`*`/`AND` 提高精度；
- 字段：主题召回高、篇名精度高；
- 限定年份、期刊级别、语言。

### 3.3 滚雪球

1. 综述的参考文献 → 经典；
2. 引用了经典的后续研究（OpenAlex `cited_by`/Google Scholar）；
3. 高产作者追踪；
4. 顶刊定向（经济研究、管理世界、中国工业经济；AER、QJE、JPE）。

### 3.4 筛选与矩阵

纳入：直接研究核心关系、权威期刊、经典+近 5 年、能拿到全文/完整题录。  
排除：泛泛提及、来源不明、信息残缺。

阅读矩阵（每篇一行）：

| 文献 | 问题 | 数据/方法 | 核心结论 | 与本文关系 | 可引用点 | 核实状态 |
|---|---|---|---|---|---|---|

## 4. 工具说明

### 4.1 lit_search.py

```bash
python scripts/lit_search.py "servitization productivity" --source both --format apa --limit 10
python scripts/lit_search.py --doi 10.3390/su10051524 --format gbt7714
python scripts/lit_search.py --title "Servitization of business" --json refs.json --bib refs.bib
```

- 自动去重（DOI/标题+年份），合并字段；
- `--oa-only` 只保留有 OA 链接的；
- `--min-cited` 对中文结果慎用（OpenAlex 中文被引覆盖不全）；
- 缺字段会标 `! 缺少：期刊/年份`，**不得直接进参考文献表**；
- OpenAlex 额度用尽会报 403；在 `~/.dsh/econ-skills.json` 写 `openalex_api_key`，或设环境变量，或 `--source crossref`。

### 4.2 refs_import.py

支持：知网“参考文献”纯文本、RIS、EndNote（`.enw`）、RefWorks、BibTeX、CSV。

```bash
python scripts/refs_import.py cnki.txt --out refs.json --bib refs.bib
python scripts/refs_import.py export.ris --merge refs.json --out refs.json
```

- 自动去重、补全空字段；
- 中文作者按 `,`/`，` 拆分，去掉“等”；
- 解析不了的条目保留并标 `needs_review`，不静默丢弃。

### 4.3 cite_format.py

```bash
python scripts/cite_format.py refs.json --style gbt7714
python scripts/cite_format.py refs.json --style apa --sort year
```

样式：`gbt7714`、`apa`、`chicago`、`aea`、`bibtex`。输出会标出缺字段。

### 4.4 fetch_oa.py / pdf_inbox.py

- `fetch_oa.py` 只下载出版商/仓库的 OA 版本，记录 license；不碰付费墙。
- `pdf_inbox.py` 处理人工下载的 PDF：SHA-256 去重、读 Info/XMP 元数据、按 DOI/标题匹配 `refs.json`、预览/执行改名、写 manifest。
- CNKI PDF 常无元数据；匹配不到就靠文件名，别硬编造。

## 5. refs.json 契约

```json
{
  "schema": "econ-refs/1",
  "items": [
    {
      "id": "1",
      "type": "J",
      "title": "...",
      "authors": ["江艇"],
      "year": 2022,
      "journal": "中国工业经济",
      "volume": "",
      "issue": "5",
      "first_page": "100",
      "last_page": "120",
      "doi": "",
      "language": "zh",
      "source_db": "CNKI",
      "verified": false,
      "needs_review": true,
      "missing_fields": [],
      "pdf_path": ""
    }
  ]
}
```

规则：
- `verified=true` 只给“已核对原文/原库”的条目；
- `source_db` 记录来源（CNKI/OpenAlex/Crossref/EndNote…）；
- `missing_fields` 非空 → 不进最终参考文献表；
- 不要在 JSON 里手写不存在的 DOI。

## 6. 引用格式

### GB/T 7714-2015

```
期刊：作者. 题名[J]. 刊名, 年, 卷(期): 起页-止页.
专著：作者. 书名[M]. 版本. 出版地: 出版者, 出版年: 页码.
学位论文：作者. 题名[D]. 保存地: 保存单位, 年份.
会议：作者. 题名[C]//论文集名. 出版地: 出版者, 年份: 页码.
电子：作者. 题名[EB/OL]. (更新日期)[引用日期]. URL.
```

示例：

```
[1] VANDERMERWE S, RADA J. Servitization of business: Adding value by adding services[J]. European Management Journal, 1988, 6(4): 314-324.
[2] 江艇. 因果推断经验研究中的中介效应与调节效应[J]. 中国工业经济, 2022(5): 100-120.
```

规则：
- 英文作者 `FAMILY G`（姓全大写，名首字母，不加点）；
- 中文作者原样；**中文文献的拼音作者不要翻转**（`Liu Weijiang` 不要变成 `WEIJIANG L`）；
- >3 位作者：中文加“, 等”，英文加“, et al”；
- 编号制按引用顺序；著者-年制按字母/拼音。

### APA 7

```
Ackerberg, D. A., Caves, K., & Frazer, G. (2015). Identification properties of recent production function estimators. Econometrica, 83(6), 2411–2451. https://doi.org/...
```

- 作者 `Family, F. M.`；≤20 位全列，>20 位列前 19 + … + 最后；
- 期刊名/卷号斜体；期号不斜体；
- 中文文献按原文，不强行罗马化。

### Chicago / AEA

- Chicago author-date：`Family, Given. Year. "Title." Journal vol (issue): pages.`
- AEA 风格接近 Chicago；具体以目标期刊 author guidelines 为准。

**通用**：全篇统一一种格式；标点、斜体、DOI 写法一致；正文标注与文末列表对应。

## 7. 全文获取

优先级：
1. OA（Unpaywall/OpenAlex/arXiv）→ `fetch_oa.py`；
2. 机构订阅（用户登录）→ 人工下载；
3. 馆际互借/作者主页/工作论文版（NBER/SSRN/RePEc）；
4. 找不到就标“未获取全文”，**不要**用摘要冒充读过。

CNKI PDF 流程：用户下载 → 放入 `pdf/` → `pdf_inbox.py` 去重/改名/匹配 → `refs.json` 的 `pdf_path` 回填。

## 8. 文献综述写法

不要“A 说了什么、B 说了什么”罗列。按主题/脉络：

1. **概念界定**：定义演进；
2. **测度方法**：各方法、优劣；
3. **关系研究**：既有结论、分歧点；
4. **述评与缺口**：不足 → 本文边际贡献。

每段结尾回到“本文如何回应”。引用要具体到观点，不要堆砌。

## 9. 交付前检查

- [ ] 每条文献都有来源（数据库/DOI/PDF）；
- [ ] 作者、年份、期刊、卷期页与原文一致；
- [ ] 没有 `missing_fields` 非空的条目；
- [ ] 正文引用编号都能在文末找到；
- [ ] 文末条目都被正文引用（或说明是背景阅读）；
- [ ] 格式全篇统一；
- [ ] PDF 文件名与 `refs.json` 可对应；
- [ ] 没有编造/占位 DOI。

## 10. 办不到 / 不要浪费时间

| 事项 | 原因 | 替代 |
|---|---|---|
| 程序化直连知网检索 | 无公开 API、JS 渲染、需登录 | 用户导出题录 + `refs_import.py` |
| 自动下载知网/万方全文 | 订阅+反爬+版权 | 用户人工下载 + `pdf_inbox.py` |
| 自动获取知网被引次数 | 登录态页面无接口 | 用户查看；英文用 OpenAlex/Crossref |
| 保证 OpenAlex 中文题录 100% 完整 | 部分缺期刊/年份 | 标缺项，回原库补 |
| 下载非 OA 论文 | 合规 | 馆际互借/作者主页/机构订阅 |

## 参考文件

| 文件 | 何时读 |
|---|---|
| `references/search-playbook.md` | 构造检索式、滚雪球、筛选、综述矩阵 |
| `references/citation-styles.md` | GB/T、APA、Chicago、AEA 细则与示例 |
| `references/sources-and-access.md` | 各库导出步骤、OA 规则、许可 |
| `references/refs-schema.md` | refs.json 字段与状态机 |
| `scripts/*.py` | 检索、导入、格式化、OA、PDF 整理 |
