---
name: econ-paper
description: Use when an economics thesis or paper needs formatting and numeric verification — extracting a school Word template's layout, filling a supplied Word template while keeping its cover/declaration/TOC, converting Markdown to docx with Chinese fonts and three-line tables, checking structure/references/table numbering, and reconciling every number with regression output. Triggers include 论文格式, 排版, Word 模板, 模板填充, 三线表, 数值核验, docx, 参考文献格式, 毕业论文, 查重前检查.
---

# 论文格式化与数值核验


目标：**Markdown 是唯一源，Word 由转换生成；论文里的每个数字都能回溯到回归结果文件。**

## 0. 两条铁律

1. **改 md，不改 docx**。docx 是生成物；直接编辑会在下次转换时被覆盖，且二进制改动无法 diff。
2. **数值只认 `results.csv` / 日志原文**。正文、表格、日志三方不一致时，以结果文件为准回改正文；禁止“修顺”数字。

## 1. 流程

```bash
# 1) 读学校模板的真实规格（页面/字体/字号/行距/标题/三线表）
python scripts/extract_template_spec.py 学校模板.docx --json spec.json --profile profile.json

# 2) 先检查 Markdown 结构，再渲染占位符并复核数值
python scripts/check_manuscript.py 05_paper/paper.md --report 05_paper/check.md
python scripts/verify_numbers.py 05_paper/paper.md \
    --facts 04_output/results.csv --table 04_output/tables.json \
    --render 05_paper/paper_rendered.md --report 05_paper/verify.md
python scripts/verify_numbers.py 05_paper/paper_rendered.md \
    --facts 04_output/results.csv --table 04_output/tables.json \
    --strict-columns --report 05_paper/verify.md

# 3A) 套模板：保留封面/声明页/目录/页眉页脚，只替换正文内容（推荐）
python scripts/fill_template.py --template 学校模板.docx --md 05_paper/paper_rendered.md \
    -o 05_paper/paper.docx --spec spec.json --meta meta.json --clean-notes --report mapping.md

# 3B) 新建文档：只套用模板的页面/字体/样式，不保留封面
python scripts/md2docx.py 05_paper/paper_rendered.md -o 05_paper/paper.docx \
    --spec profile.json --toc

# 4) 对最终 docx 再做一次结构检查并抽查
python scripts/check_manuscript.py 05_paper/paper.docx --report 05_paper/check_docx.md
```

### 1.1 两种排版模式

| 模式 | 适用 | 行为 |
|---|---|---|
| `fill_template.py` | 学校给了完整 `.docx` 模板 | 保留封面、声明页、目录域、页眉页脚、末尾表格；按模板标题匹配并替换正文 |
| `md2docx.py` | 没有模板，或只要样式 | 新建 docx，套用页面/字体/字号/三线表；封面需自己加 |

`fill_template.py` 的通用性来自“读模板结构”而不是写死某个学校：

- 自动识别模板中真实使用的标题样式（`样式1`/`样式2` 这类自定义样式也能识别）；
- 标题匹配：精确 → 常见别名（绪论/引言、结论/结论与建议）→ 模糊相似度 → 同层级顺序；
- 匹配报告列出每一对；不匹配的模板章节清空示例内容，不匹配的 Markdown 章节会提示；
- `--map` 可手工覆盖，例如 `{"一、相关概念及理论基础": "二、文献综述"}`；
- `--meta` 填封面：题目、英文题目、学院、专业、班级、姓名、学号、导师、日期；
- `--clean-notes` 删除模板封面/正文中以“注：”开头的填写说明；
- `--replace-headings` 用 Markdown 标题替换模板标题文字（保留模板样式）；
- 目录域保留，打开 Word 后“更新域/更新目录”即可；
- Markdown 首行的 `# 论文题目` 会被自动识别为文档标题并从章节树中剥离，后续 `## 摘要` 等自动升为一级章节，与模板层级对齐；
- 有未匹配的 Markdown 章节时返回退出码 1（仍写出 docx 供排查），查看 `--report mapping.md` 并用 `--map` 覆盖，或加 `--append-extra` 追加到末尾；图片按 **Markdown 文件所在目录** 解析。

先用 `--list` 看模板结构，再 `--dry-run` 看映射，确认后生成。

## 2. 模板识别（extract_template_spec）

输出：
- `page`：正文节（body 末尾 `sectPr`）的纸张、页边距、页眉页脚距、装订线、页码起始；
- `sections`：按文档顺序的全部分节页面设置（封面节/正文节可分别核对）；
- `key_styles`：标题/正文的中英文字体、字号、行距、缩进、对齐；
- `outline_head`：标题骨架（排除目录页）；
- `table.likely_three_line`；
- `profile`：直接喂给 `md2docx.py --spec` / `fill_template.py --spec`。

`profile` 的标题字号取自**文档实际使用的标题样式**（例如 `样式1`），不是模板里可能从未使用的内置 `Heading 1`；正文取实际正文段落的样式；字体/字号/行距沿 `basedOn` 链递归继承，避免自定义标题样式丢字体。行距区分 `line_spacing_rule`：倍数用 `line_spacing`，固定值/最小值用 `line_spacing_pt`，下游按 `EXACTLY`/`AT_LEAST` 应用，不会把 20pt 当成 0.71 倍。

三个实测坑（脚本已处理）：

1. **单位换算**：OOXML `w:pgMar`/`w:pgSz` 是 twip（1/20 磅），cm = twip × 2.54 / 1440；写成 `/20/2.54` 会把 A4 算成 234×331cm。
2. **标题靠 basedOn 继承**：中文模板常用自定义样式（`styleId=15`、`name=样式1`）`basedOn` 标准 `heading 1`；必须递归解析，否则标题骨架为空。
3. **目录条目 ≠ 标题**：`toc 1`/`toc 2` 是目录；不能用 `_Toc` 判断（Word 给真实标题也插 `_Toc` 书签）。可靠判据是段落含 `PAGEREF` 域，或“制表符 + 尾随页码”。

局限：脚本读样式表，不读直接格式/域代码/文本框；模板若大量直接格式，需人工比对封面/摘要/参考文献页。

## 3. Markdown 约定

```markdown
# 论文题目（可选，或用 --title）

## 摘要
正文……

**关键词**：关键词1；关键词2；关键词3

## 一、引言
……

### （一）研究背景

表5-1 主要变量描述性统计

| 变量 | 样本量 | 均值 | 标准差 |
|---|---:|---:|---:|
| TFP | 30131 | 2.145 | 0.512 |

注：数据来源于 CSMAR。

![图5-1 趋势图](figures/trend.png)

$$
TFP_{it} = \alpha + \beta Serv_{it} + \gamma X_{it} + \mu_i + \lambda_t + \varepsilon_{it}
$$
```

- 首行 `# 论文题目` 自动作为文档标题（居中大字，不进目录），其后 `##`/`###` 对应 Word Heading 1–2；若不用文档标题，可直接从 `## 摘要` 开始或用 `--title` 指定；目录域依赖标题样式。
- 表格用管道表；题注 `表X-X` 放表上方（脚本会移到表格前）。
- 图片 `![题注](路径)`；题注放图下方。
- 公式用 `$$...$$` 块；`md2docx` 以文本/Cambria Math 呈现，不生成 OMML。复杂公式用 Word 公式编辑器或平台提供的文档处理技能后补。
- 参考文献用纯文本编号列表；不要依赖转换器自动识别引用。
- `<!-- pagebreak -->` 或 `\pagebreak` 强制分页。

## 4. 中文论文常见格式

具体以学校手册为准，不要默认套用。

| 元素 | 常见要求 |
|---|---|
| 正文 | 宋体小四（12pt），1.5 倍行距，首行缩进 2 字符 |
| 一级标题 | 黑体三号（16pt），居中/左对齐 |
| 二级标题 | 黑体四号（14pt） |
| 三级标题 | 黑体小四（12pt） |
| 英文/数字 | Times New Roman |
| 表格 | 三线表，表题在上，表注在下，五号字 |
| 图 | 图题在下，居中 |
| 公式 | 居中，编号右对齐 |
| 页边距 | 上下 2.54cm，左右 3.17cm（或按学校） |
| 参考文献 | GB/T 7714，五号/小四 |
| 页码 | 页脚居中；正文从 1 开始（分节） |

`md2docx.py` 会设置：页面/页边距、正文中英文字体、1.5 行距、首行缩进 2 字符、标题字体字号、三线表、页脚页码、可选目录域。

**做不到**：严格按学校模板的每一个样式（封面、页眉、分节页码、公式编号、脚注）100% 还原。需要时用 `--base-docx` 保留模板样式，再用平台提供的文档处理技能做 OOXML 级调整。

## 5. md2docx 参数与坑

| 参数 | 作用 |
|---|---|
| `--spec profile.json` | 应用模板的页面/字体/字号 |
| `--base-docx 模板.docx` | 以模板为基础文档（保留页眉页脚/样式），清空正文后追加；**会丢失封面/声明页/目录**，完整套模板请用 `fill_template.py` |
| `--title` | 正文前加居中标题 |
| `--toc` | 插入目录域；打开 Word 后右键“更新域”生成页码 |
| `--no-page-numbers` | 不自动加页码 |

坑：
- `--base-docx` 会保留模板的页眉/页脚/节设置；若模板有封面，转换内容会追加在封面后，需手工分节。模板页脚已有 `PAGE` 域时不会重复添加页码。
- 目录域不会自动计算页码，必须在 Word 中更新；WPS 也支持“更新目录”。
- 三线表用 OOXML 边框实现；按 Markdown 分隔行的 `:` 设置数字右对齐/居中，并给每行设 `cantSplit` 防跨页断行；粘贴到其他文档时可能丢失边框，最终交付走本脚本生成的 docx。
- 表格列宽自动；列多时可能挤压，建议 6–8 列以内，或拆表。
- 图片路径相对 md 文件解析（`md2docx.py` 与 `fill_template.py` 已统一）；找不到会写 `[缺图: ...]`，不会静默跳过。
- 公式支持多行 `$$...$$` 与单行 `$$...$$`；二者均渲染为居中 Cambria Math 文本，不生成 OMML。

## 6. 数值核验（最关键）

### 6.1 占位符（推荐）

正文不手写系数，而写：

```markdown
基准回归系数为 {{M1.service_ratio.b}}（标准误 {{M1.service_ratio.se}}），
样本量 {{M1.N}}，调整 R² 为 {{M1.r2_a}}。
```

`verify_numbers.py --render paper_rendered.md` 用 `results.csv` 替换；回归重跑后重新渲染，正文不会漂移。

支持：

```
{{M1.service_ratio.b}}   {{M1.service_ratio.se}}   {{M1.service_ratio.p}}
{{M1.N}}                 {{M1.r2_a}}                {{M1.F}}
{{M1.b:6}}               # 6 位小数
```

模型只有 1 个核心变量时可简写 `{{M1.b}}`/`{{M1.se}}`；多个核心变量时必须写全 `model.term.stat`。表格里为避免 Markdown 把 `***` 误解析，可用反引号包裹占位符（`` `{{M1.b}}`*** ``）；渲染时反引号会一并剥离，系数不会被排成 Consolas 等宽字体。

### 6.2 近似数字扫描

对正文每个数字，若与某个事实值相对差 ≤5% 但不完全相等，标“疑似誊写误差”。能抓住 102.872 vs 102.709、7.31 vs 7.27 这类事故；会有人工复核成本，报告只列线索，不自动改。

### 6.3 表格比对

`parse_rtf.py --json-out tables.json` 把 esttab 表转成行/列；`verify_numbers.py --table` 检查每个系数/SE/N/R² 是否能在 `results.csv` 找到。找不到 → 硬错误。若表列经过重排/分组，在 `tables.json` 对应表对象里显式加 `"columns": ["M1", "M2", ...]`（或 `{"1": "M1", "2": "M2"}`）指定列→模型映射；数值出现在其他模型而非映射列时，报告「疑似列对应错误」，加 `--strict-columns` 可升级为硬错误。

### 6.4 三方核验

```
正文（渲染后 md） = 表格（RTF/CSV） = 结果文件（results.csv / 日志）
```

任一方不一致：以 `results.csv` 为准，回改正文/表格，重新生成 docx，再核验。

### 6.5 重跑后

1. 重跑 Stata（`econ-stata`）；
2. 重新解析全部表（`parse_rtf.py`）；
3. 重新渲染占位符（`--render`）并对渲染稿复核（`--strict-columns`）；
4. 一次性生成 docx（不要先生成未渲染稿再覆盖）；
5. 再跑 `verify_numbers.py` 与 `check_manuscript.py`（后者同时检查最终 docx）。

## 7. 结构与参考文献检查

`check_manuscript.py` 检查 md 或 docx（docx 能识别中文自定义标题样式与大纲级别）：

- 必需章节（摘要/关键词/Abstract/绪论/文献综述/研究设计/结论/参考文献）；
- 参考文献编号连续、类型标识、年份；
- 正文 `[n]` 是否都能在文末找到；未被引用的条目；
- 表/图题注编号与正文引用；
- 摘要字数、关键词数量、篇幅。

它不能判断“内容质量”，只做机械完整性检查。

## 8. 交付前清单

- [ ] md 是唯一源；docx 由脚本生成；
- [ ] 按学校模板的页面/字体/字号/行距；
- [ ] 三线表、表题在上、表注在下；
- [ ] 图题在下、图内文字可读；
- [ ] 目录/页码已更新；
- [ ] 所有占位符已渲染，无 `{{...}}` 残留；
- [ ] `verify_numbers.py` 无硬错误与疑似列对应错误；
- [ ] `check_manuscript.py` 对 md 与最终 docx 均无缺章/编号错误；
- [ ] `fill_template.py` 映射报告无未匹配 Markdown 章节；
- [ ] 参考文献格式统一、无“待核实”；
- [ ] 摘要/关键词/Abstract 齐全；
- [ ] 附录、致谢、原创性声明（按学校）；
- [ ] 文件名规范（姓名_学号_题目.docx）。

## 9. 办不到 / 不要浪费时间

| 事项 | 原因 | 替代 |
|---|---|---|
| 直接编辑 docx 改格式 | 下次转换覆盖、无法 diff | 改 md 重新生成；精细调整用平台文档处理技能 |
| 100% 还原任意学校模板 | 直接格式/域/文本框/封面差异 | `fill_template.py` 保留模板骨架 + `--map`/`--meta`；仍建议人工比对封面/声明页 |
| 生成可编辑 OMML 公式 | python-docx 不支持 | Word 公式编辑器/平台文档处理技能后补 |
| 自动判断表格列该对应哪个模型 | 表头信息不足 | 在 `tables.json` 加 `columns` 显式映射 + `--strict-columns`，并逐列核对 |
| 自动改写不显著结论 | 学术不端 | 如实报告 |

## 参考文件

| 文件 | 何时读 |
|---|---|
| `references/format-specs.md` | 中文论文排版细则、三线表、标题/图表/公式 |
| `references/verification-protocol.md` | 三方核验流程、舍入规则、重跑刷新 |
| `references/docx-pitfalls.md` | OOXML 单位、样式继承、目录域、字体 |
| `assets/profile.example.json` | 模板 profile 示例 |
| `assets/paper-template.md` | 论文 Markdown 骨架 |
| `scripts/fill_template.py` | 套用任意 Word 模板（保留封面/目录） |
| `scripts/*.py` | 模板识别、转换、核验、结构检查 |