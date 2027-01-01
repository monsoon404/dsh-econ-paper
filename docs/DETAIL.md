# 经济学实证研究技能（dsh-econ-paper）

这个插件把五个经济学论文技能注册为 DSH 技能，安装后**每个会话**都能直接调用，并且可以通过更新插件包来更新技能，不需要再手工复制 `~/.dsh/skills`。

## 包含的技能

| 技能 | 用途 |
|---|---|
| `econ-research` | 选题、可行性、流程门控、项目脚手架、环境自检 |
| `econ-literature` | 文献检索、知网/RIS/EndNote 导入、引用格式、OA PDF |
| `econ-data` | 数据获取、CSMAR/Wind/NBS 导出转换、体检、清洗、面板、IV |
| `econ-stata` | 回归代码生成/运行、esttab 表、排障、结果核验 |
| `econ-paper` | 任意 Word 模板填充、md→docx、三线表、数值核验 |

## 怎么用

在新会话里直接说：

- “用 **econ-stata** 跑基准回归”
- “用 **econ-data** 清洗这个面板”
- “用 **econ-literature** 检索文献”
- “用 **econ-paper** 按这个模板排版”
- 不确定时：“用 **econ-research** 规划”

模型会自动加载技能；不需要斜杠命令。

## 安装

从包目录或打包好的 `.tgz` 安装：

```sh
dsh plugin add .
# 或
dsh plugin add .\dist\dsh-econ-paper-1.0.6.tgz
```

桌面端可在 **Plugins → Add plugin** 里选择本包目录或 tgz 文件。发布到 npm 之后也可直接 `dsh plugin add dsh-econ-paper`。

## 配置

邮箱、Stata 路径等是使用者自己的本机设置，由使用者本人填写在用户级配置文件里——插件本身不含任何个人信息，也不预置邮箱或路径。文件名沿用 `econ-skills.json`，旧配置无需迁移：

```json
~/.dsh/econ-skills.json
{
  "email": "you@example.edu.cn",
  "stata_exe": "D:/Stata18/StataMP-64.exe",
  "openalex_api_key": "",
  "s2_api_key": "",
  "fred_api_key": ""
}
```

## 更新

见 `UPDATING.md`。本插件安装为本地目录链接时，修改 `skills/` 下的文件后，在 **Plugins** 里禁用再启用本插件（或调用 `set_plugin` 重新组合）即可重载；分发版（npm / 目录）则替换包目录并重新安装。

## 数据与 Stata 脚本的可靠性（1.0.5 起）

- `econ-data/scripts/clean_panel.py`：读取 CSV/Excel 时按 `dtypes` 保留股票代码等字段的前导零（`000001` 不再变成 `1`）；输出 `.dta` 时写入真正的 Stata 118 格式并保留变量标签；合并定宽数字代码时自动补零对齐；`codebook.md` 增加「样本筛选与流失」表。
- `econ-data/scripts/data_probe.py`：读取 CSV 保留前导零；Markdown 报告的变量表显示均值与标准差。
- `econ-stata/scripts/make_do.py`：字符串型的 id/time/absorb/cluster 自动 `encode` 为 `<var>_n` 并通过 `$V_*` 引用，避免 `xtset`/`reghdfe` 的 `r(109)` 错误。
- 这些修复在 1.0.5 用合成 CSMAR 面板和 Stata 18 做过端到端复测；完整说明见 `CHANGELOG.md`。

## Word 排版与数值核验（1.0.6 起）

- 模板规格提取取正文节而不是封面节，输出 `sections`、页眉页脚距、装订线、页码起始；固定行距按磅值 `EXACTLY`/`AT_LEAST` 应用；标题样式沿 `basedOn` 继承字体、字号、行距。
- Word 模板填充：Markdown 首行 `# 论文题目` 会自动作为文档标题并从章节树剥离；图片按 Markdown 文件所在目录解析；存在未匹配的 Markdown 章节时退出码为 1（仍写出 docx 供排查，可用 `--map` 覆盖或 `--append-extra` 追加）；`--clean-notes` 覆盖全文段落与表格。
- `md2docx.py`：单行 `$$...$$` 不吞后续正文；三线表按 `---:` 设置对齐并设置 `cantSplit`；表题识别收紧；表格字体随 profile；页眉页脚距/方向与页脚页码域去重。
- `verify_numbers.py`：反引号包裹的占位符渲染时自动剥离；`tables.json` 支持 `columns`/`model_map` 显式列→模型映射；`--strict-columns` 将列错位升级为硬错误。
- `check_manuscript.py`：读取 docx 时按 body 顺序识别中文自定义标题样式与 `outlineLvl`，不再误报缺章。
- 同步自同源技能 `wb-enco-paper` v2.0.2；完整说明与回归记录见 `CHANGELOG.md`。

## 能力边界

- 知网检索/全文、NBS `easyquery`、CSMAR/Wind 免登录抓取：受 API、登录和许可限制，**不做绕过**；提供导出文件解析和页面操作引导。
- 任意 Word 模板：保留封面/声明/目录/分节/末尾表格；公式 OMML、复杂文本框和 100% 直接格式还原仍可能需人工。
- 数值核验依赖 `results.csv`；没有结果文件时只能做结构检查。

详细说明见本文件与包内 `README.md`。
