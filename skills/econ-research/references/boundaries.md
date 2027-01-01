# 能力边界（2026-12 实测）

回答“能不能自动……”时，用本表，不要凭感觉承诺。

## 1. 能做（已实测）

| 能力 | 工具 | 证据 |
|---|---|---|
| OpenAlex 检索 | `econ-literature/scripts/lit_search.py` | HTTP 200；中文/英文查询有结果 |
| Crossref 检索/DOI | 同上 | HTTP 200；DOI 元数据 |
| 知网/RIS/EndNote/BibTeX 题录解析 | `refs_import.py` | 合成样例全部通过 |
| GB/T 7714/APA/Chicago/AEA 格式化 | `cite_format.py` | 与人工排版逐字比对 |
| OA PDF 下载 | `fetch_oa.py` | arXiv PDF 2.1MB 下载成功；MDPI 403 被正确报告 |
| PDF 去重/改名/匹配 | `pdf_inbox.py` | SHA-256、Info/XMP 解析 |
| World Bank 取数 | `econ-data/scripts/fetch_data.py` | HTTP 200，中美 GDP 取到 |
| CSMAR/Wind/NBS 导出转换 | `import_exports.py` | 合成三种布局通过 |
| 面板体检/清洗 | `data_probe.py`、`clean_panel.py` | 2400 行合成面板通过 |
| Stata 批处理运行 | `econ-stata/scripts/stata_run.py` | Stata 18 IC，`end of do-file`，r() 定位 |
| do 文件生成 | `make_do.py` | reghdfe/ivreghdfe 端到端，`results.csv` + RTF |
| RTF/日志解析 | `parse_rtf.py`、`parse_log.py` | 三模型表/日志解析 |
| 模板规格提取 | `extract_template_spec.py` | 真实学年论文模板；实际使用样式 18/15pt |
| 任意 Word 模板填充（保留封面/目录/分节） | `fill_template.py` | 2026 模板：26 标题匹配、封面/声明/7 分节/5 表保留 |
| md→docx（字体/三线表/目录） | `md2docx.py` | 生成 docx，边框/缩进/字体检查 |
| 三方数值核验 | `verify_numbers.py` | 占位符/近似数字/表格比对 |
| 结构/参考文献检查 | `check_manuscript.py` | 章节/编号/引用 |
| 项目脚手架/环境自检 | `scaffold_project.py`、`preflight.py` | 生成目录/JSON |

## 2. 不能做（实测，别重试）

| 需求 | 实测证据 | 替代 |
|---|---|---|
| 知网程序化检索 | 检索页 JS 渲染，无公开 API，需登录 | 用户导出题录 → `refs_import.py` |
| 知网/万方全文自动下载 | 订阅 + 反爬 + 版权 | 用户浏览器下载 → `pdf_inbox.py` |
| 知网被引次数 | 登录态页面无接口 | 人工查看；英文用 OpenAlex |
| 国家统计局 `easyquery` | **HTTP 403，WAF `reason:UrlACL`**；换 UA/Referer/headless Edge 仍 403 | 人工导出 Excel → `import_exports.py --format nbs` |
| 统计年鉴自动读数 | 表体是 JPG | 人工录入/OCR |
| CSMAR 免登录抓取 | 200 但 2KB JS 空壳 | 登录导出 |
| Wind 免登录抓取 | 连接失败（URLError），无网页入口 | Wind 客户端/WindPy 导出 |
| FRED 默认直连 | `fredgraph.csv` 超时 | `FRED_API_KEY`；或 World Bank |
| IMF API | HTTP 403 | 人工下载 |
| OECD SDMX 默认 | HTTP 406（format 参数） | 改 `json-structure-2.0.0` 或人工 |
| Semantic Scholar 稳定检索 | HTTP 429 | 用 OpenAlex |
| Unpaywall 无邮箱 | HTTP 422 | 真实邮箱 |
| 出版商反爬（MDPI 等） | HTTP 403 | 浏览器下载 |
| 100% 还原学校模板 | 直接格式/域/文本框/封面 | `fill_template.py` 保留模板骨架 + `--map`/`--meta`；人工比对关键页 |
| 生成可编辑 OMML | python-docx 不支持 | Word 公式编辑器/平台文档处理技能 |

## 3. 用户必须提供

| 项 | 为什么 | 怎么给 |
|---|---|---|
| 真实邮箱 | Unpaywall/Crossref polite pool | `UNPAYWALL_EMAIL` / `CROSSREF_MAILTO` |
| Stata 授权 | 回归 | 安装后用 `--stata` 指定 |
| 数据导出文件 | NBS/CSMAR/Wind 需登录 | 放 `02_data/raw/` |
| 知网题录导出 | 无 API | `01_literature/` |
| 学校模板/格式手册 | 排版 | `00_admin/` |
| 目标期刊/引用风格 | 格式 | 告知 |
| 数据许可/伦理 | 合规 | 告知/文件 |

## 4. 可选增强

| 项 | 作用 |
|---|---|
| `OPENALEX_API_KEY` | 避免共享日额度 |
| `S2_API_KEY` | Semantic Scholar 稳定 |
| `FRED_API_KEY` | FRED 取数 |
| `pip install pypdf` | PDF 首页文本/DOI 提取（`pdf_inbox.py` 可选） |
| `pip install pandas openpyxl` | 系统 Python 跑数据脚本 |
| Playwright/浏览器工具 | 用户登录后自动检索（需额外配置，本技能未内置） |

## 5. 决策树：用户要数据/全文

```
要知网全文？
├─ 有机构权限 → 用户登录下载 → pdf_inbox.py
└─ 无权限 → 馆际互借/作者主页/预印本；找不到就标“未获取全文”
要统计局数据？
├─ 宏观跨国 → World Bank（自动）
└─ 中国省际/月度 → 用户在国家数据导出 → import_exports.py
要 CSMAR/Wind？
└─ 用户登录/客户端导出 → import_exports.py
要英文论文全文？
├─ 有 DOI → fetch_oa.py（OA）
└─ 无 OA → 机构订阅/馆际互借
```

## 6. 不要承诺的事

- “我可以直接下知网 PDF”；
- “我能免登录抓统计局/Wind/CSMAR”；
- “我能保证模板 100% 一样”；
- “我能自动判断哪个模型设定是对的”；
- “我可以帮你把结果改显著”；
- “我能保证 OpenAlex 题录完整”。

## 7. 未实测项（诚实标注）

以下路径**未在本机实测**，使用前需验证：

- WindPy（需 Wind 终端授权）；
- CSMAR 新版导出菜单（不同学校版本不同）；
- 知网新版导出格式（可能变化）；
- OECD/IMF 的其他接口；
- `pypdf` 文本提取（未安装）；
- `--base-docx` 复杂模板（封面/分节）；
- Word 域自动更新（需人工在 Word 中更新）。
