# dsh-econ-paper

![dsh-econ-paper](assets/icon.png)

Empirical-economics paper skills for [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness) (`dsh`). One bundle registers five model-invocable skills, so every session can call them by name instead of copying anything into `~/.dsh/skills`.

中文说明见下方 [中文](#中文)。

## Skills

| Skill | What it covers |
|---|---|
| `econ-research` | Scope the research question, gate the workflow, scaffold a project, check the environment |
| `econ-literature` | OpenAlex and Crossref search, CNKI/Wanfang/RIS/EndNote/BibTeX import, GB/T 7714 · APA · Chicago · AEA citations, open-access PDFs |
| `econ-data` | CSMAR/Wind/NBS export conversion, profiling, missing values and bounds, winsorizing, panel construction, leave-one-out instruments |
| `econ-stata` | Generate and run `reghdfe` / `ivreg2` / `ivreghdfe` do-files, `esttab` tables, troubleshooting, reconciling paper numbers with results |
| `econ-paper` | Fill any school Word template, Markdown → docx with Chinese fonts and three-line tables, structure and numeric verification |

## Install

From this package directory or a packed tarball:

```sh
dsh plugin add .
# or
dsh plugin add .\dist\dsh-econ-paper-1.0.6.tgz
```

In the Desktop app use **Plugins → Add plugin** and pick the package folder or the `.tgz` file. Once the package is published to npm, `dsh plugin add dsh-econ-paper` installs it directly.

## Use

Name a skill in an ordinary message; no slash command is required.

- “用 econ-stata 跑基准回归”
- “用 econ-paper 按这个模板排版”
- “用 econ-research 规划一下这篇论文”

## Requirements

- DSH `^0.3.0-rc.1 || ^0.4.0-rc.1` (verified on 0.3.0-rc.1, 0.4.0-rc.1 and 0.4.0-rc.2).
- Python 3.9+ on `PATH` for the bundled scripts (`python` on Windows, `python3` elsewhere).
- Stata 17+ only when `econ-stata` should actually run regressions; generating do-files and reading logs works without it.
- The docx scripts need `python-docx` and `lxml`. DSH's bundled Python already provides them; a separate interpreter needs both installed.

## Configuration

Scripts read a user-level file named `~/.dsh/econ-skills.json`. This is where **you** enter your own settings (email, Stata path, API keys); the plugin itself ships no personal information. The file name is unchanged so existing setups continue to work:

```json
{
  "email": "you@example.edu.cn",
  "stata_exe": "D:/Stata18/StataMP-64.exe",
  "openalex_api_key": "",
  "s2_api_key": "",
  "fred_api_key": ""
}
```

`email` is required by the Unpaywall and OpenAlex polite pools; `stata_exe` is only needed when Stata itself is launched.

## Limitations

- CNKI search, NBS `easyquery`, and CSMAR/Wind scraping need logins or licences. The skills parse exported files and guide the manual steps; they do not bypass paywalls or logins.
- Word templates: covers, declaration pages, TOC fields, section breaks and trailing review tables are preserved. OMML equations, complex text boxes, and pixel-exact direct formatting may still need manual work.
- Numeric verification needs the regression output (`results.csv` or a log). Without it only structural checks are possible.

## Updating

See `UPDATING.md`. For a local link install, edit `skills/` and recompose the profile; the provider reads each `SKILL.md` at discovery and load time.

## License

MIT

## 中文

面向经济学实证论文的五个技能，安装后每个会话都能直接点名调用：

- `econ-research`：选题与流程总控
- `econ-literature`：文献检索与引用（知网/RIS/EndNote 导入，GB/T 7714 等格式，OA PDF）
- `econ-data`：CSMAR/Wind/统计局导出转换、体检、清洗、面板与工具变量
- `econ-stata`：reghdfe/ivreg2/ivreghdfe 回归代码生成与运行、esttab 表、排障与数值核对
- `econ-paper`：任意 Word 模板填充、md→docx、三线表、结构与数值核验

安装：

```sh
dsh plugin add dsh-econ-paper
```

使用者自己的配置（邮箱、Stata 路径、各 API key 等，可选）写在 `~/.dsh/econ-skills.json`；插件不含任何个人信息。技能正文、脚本与资源都在 `skills/` 下，更新方式见 `UPDATING.md`；能力边界见 `docs/DETAIL.md`。
