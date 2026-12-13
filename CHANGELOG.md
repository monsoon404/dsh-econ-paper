# Changelog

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
