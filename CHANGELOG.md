# Changelog

## 1.0.6 — 2027-01-02

- 同步 WorkBuddy 侧同源技能 `wb-enco-paper` v2.0.2 的 Word 排版与数值核验修复（原诊断 3 个 P0、7 个 P1、7 个 P2，另含 2 项回归补充）：
  1. `econ-paper/scripts/extract_template_spec.py`：取正文节 `sectPr` 并输出 `sections`；解析页眉/页脚距、装订线、页码起始；`lineRule=exact/atLeast` 输出 `line_spacing_pt` + `line_spacing_rule`；沿 `basedOn` 链继承字体/字号/行距；
  2. `econ-paper/scripts/md2docx.py`：文档级 H1 作为居中标题并自动提升后续标题层级；单行 `$$...$$` 不再吞后续正文；表格按 `---:` 对齐、`cantSplit` 防断行、表头重复、字体跟随 profile；表题识别收紧；页眉页脚距/方向与页脚 `PAGE` 域去重；
  3. `econ-paper/scripts/fill_template.py`：图片统一按 Markdown 文件所在目录解析；未匹配 Markdown 章节返回退出码 1；按序匹配增加相似度门槛；分节符/分页符按原相对位置保留；`--clean-notes` 覆盖全文段落与表格单元格；
  4. `econ-paper/scripts/check_manuscript.py`：按 body 顺序遍历 docx，识别中文自定义标题样式与 `outlineLvl`；
  5. `econ-paper/scripts/verify_numbers.py`：渲染时剥离占位符两侧反引号；`tables.json` 支持 `columns`/`model_map` 显式列映射，跳过表头行，新增 `--strict-columns` 与“疑似列对应错误”报告；
  6. 同步 `econ-paper/references/docx-pitfalls.md`、`format-specs.md`、`verification-protocol.md`、`assets/profile.example.json`、`assets/paper-template.md` 与 `econ-paper/SKILL.md`（含先渲染后一次生成、再检查最终 docx 的主线顺序）；`office-docx` 等 DSH 专有名称改为平台通用表述。
- 行为变更：`fill_template.py` 在存在未匹配 Markdown 章节时退出码由 0 改为 1（仍写出 docx 供排查）；其余新字段/参数为可选、向后兼容。
- 复测：按 `wb-enco-paper` v2.0.2 的 T1–T8 及补充用例在本包脚本上回归通过；全部 Python 脚本语法通过。

## 1.0.5 — 2026-12-31

- 修复 6 个原包脚本漏洞（由 WorkBuddy 侧技能锻造师在「整理基准回归所需数据」实测中发现并验证，修复后已用合成 CSMAR 面板 + Stata 18 端到端复测通过）：
  1. `econ-data/scripts/clean_panel.py`：`dtypes` 改为**读取阶段**生效——原先 CSV 先被推断成数值再 `astype(str)`，`stkcd=000001` 会丢前导零变成 `1`；
  2. `clean_panel.py` `write_frame`：输出 `.dta` 真正写 Stata 118 格式（含中文变量标签；非法列名自动改名并记入警告）——原先把 CSV 文本存成 `.dta`，Stata `use` 报错；
  3. `clean_panel.py` `_cast_for_merge`：定宽数字代码（如 6 位股票代码）合并键左侧补零对齐，避免 0% 匹配；
  4. `clean_panel.py` `codebook`：新增「样本筛选与流失」表（初始 N → 合并/各筛选步 → 最终 N）；
  5. `econ-data/scripts/data_probe.py`：读 CSV 保留前导零代码列；Markdown 报告变量表新增**均值、标准差**列（此前只算不展示）；
  6. `econ-stata/scripts/make_do.py`：字符串的 id/time/absorb/cluster 自动 `encode` 成 `<var>_n` 并经 `$V_*` 引用——原先 `xtset`/`reghdfe absorb()/cluster()` 遇字符串变量直接报 `r(109)`。
- 复测记录：1503 行合成面板 → 1261 行；合并匹配 1203/1503；`.dta` 输出 pandas/Stata 均可读且标签完整；字符串 ID 基准回归 N=1000/947 正常出表。


## 1.0.4 — 2026-12-28

- 适配 DSH `0.4.0-rc.1`：`engines.dsh` 由 `^0.3.0-rc.1` 扩为 `^0.3.0-rc.1 || ^0.4.0-rc.1`。
- 核对 0.3.0-rc.1 → 0.4.0-rc.1 的升级指南：没有条目涉及本插件使用的 `ctx.skills.registerProvider`、技能清单字段或 `dsh.bundle` 清单；插件代码不变。
- README、INSTALL 中的 DSH 版本要求与示例安装包名同步更新。

## 1.0.3 — 2026-12-16

- 描述措辞澄清：邮箱、Stata 路径等是**使用者本机**在 `~/.dsh/econ-skills.json` 中填写的配置，插件本身不含任何个人信息（locale 中英文描述、README、INSTALL、docs/DETAIL 同步修改）。
- 移除 `cnrds-access.md` 中的 CNRDS 账号名（改为通用表述）。

## 1.0.2 — 2026-12-16

- `econ-data`：新增 CNRDS 采集经验 `references/cnrds-access.md`（登录/订阅与试用识别/下载队列→7z→解包的完整流程，字段速查，10 条坑），SKILL.md 增 §12 与数据源行。
- 实测：CNRDS 个人账号订阅 29 个基础库（含机构投资者持股 IORD）；创新专利研究 CIRD 仅试用 2018–2020、数字化转型 CDTD 试用 2012–2014；CNRDS 机构持股与原 CSMAR Inst 相关约 0.72（口径不同，不可精确复现）。

## 1.0.1 — 2026-12-15

- `econ-data`：新增 CSMAR 直采路径（无机构订阅 / 网页标签页不稳定时）。
  - 新增 `references/csmar-api-access.md`：鉴权头、saveOutline→pack→轮询→recordDownload→filehost 全链路、常用表 id、12 条实测坑与验证方法。
  - 新增 `scripts/csmar_fetch.py`：`--dbs/--tree/--fields/--download`，只依赖标准库，凭证走环境变量，内置 Range 并行分块下载。
  - SKILL.md 数据源表补 CSMAR 权限说明，新增 §11 与参考文件条目。
- 2026-12-15 实测：官方 `data.csmar.com` 的学校邮箱账号无数据库订阅（usable=0，单表页显示无权限）；
  经授权门户进入的镜像站（如 `datat.hd11.kstgg.com`）可下载，但页面标签页频繁自关，故以接口脚本为准。

## 1.0.0 — 2026-12-13

- 包名由本地包 `@local/econ-skills` 改为可发布的 `dsh-econ-paper`，版本线重新从 1.0.0 开始。
- 插件行 id 由 `econ-skills` 改为 `dsh-econ-paper`，技能提供方名称同步更新。
- 补全中英文 `locale` 元数据、英文 README 与 `docs/DETAIL.md`，面向 DSH 插件市场的卡片和详情页。
- 新增 MIT `LICENSE`、`.gitignore`、`PUBLISHING.md` 与 `submission/awesome-dsh-plugin.yml`，使目录成为可直接发布的仓库形态。
- 五个技能正文、脚本与资源未改动；用户配置仍是 `~/.dsh/econ-skills.json`。

## 0.1.0 — 2026-12-12（原 `@local/econ-skills` 1.0.0）

- 首次打包为 DSH 插件（bundle）。
- 注册五个技能：`econ-research`、`econ-literature`、`econ-data`、`econ-stata`、`econ-paper`。
- 支持任意 Word 模板填充（`fill_template.py`），保留封面/声明页/目录域/分节/末尾评议表。
- 邮箱与 Stata 路径从 `~/.dsh/econ-skills.json` 读取。
- 技能更新通过替换包内 `skills/` 并重新组合 profile 完成。
