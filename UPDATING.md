# 更新说明

## 本地目录安装（推荐给作者）

插件以本地目录链接方式安装时，`skills/` 就是权威副本。

1. 修改 `skills/<skill>/` 下的 `SKILL.md`、`references/`、`scripts/`、`assets/`；
2. 修改 `package.json` 的 `version`（例如 `1.0.0` → `1.0.1`）；
3. 在 **Plugins** 里对本插件执行一次禁用→启用，或调用 `plugin_manager` 的 `set_plugin`（`enabled: true`）触发 profile 重新组合；
4. 新会话或下一次技能发现即可读到新正文；已打开会话需要重新加载技能。

DSH 的文件监视器会跟踪本地链接包的文件变化；重新组合后无需重启整个应用。若修改了 `index.js`/`package.json` 本身，建议重启 DSH 或重新安装。

## npm 安装（市场用户）

发布新版本后，用户在 **Plugins → Update** 或运行：

```sh
dsh plugin add dsh-econ-paper@<version>
```

注意：pnpm 可能不解析发布不足 24 小时的最新版本，需要显式写版本号才能立刻装上。

## 从 1.0.4 及更早版本升级到 1.0.5

1.0.5 只改了 `skills/econ-data/scripts/clean_panel.py`、`data_probe.py` 与 `skills/econ-stata/scripts/make_do.py` 的脚本实现，并更新 `CHANGELOG.md` / 文档；技能名、配置路径 `~/.dsh/econ-skills.json` 和用户数据格式都不变。已安装用户更新到 1.0.5 后重新加载技能即可，旧配置继续生效。

## 从 1.0.5 升级到 1.0.6

1.0.6 同步了 `wb-enco-paper` v2.0.2 的 Word 排版/数值核验修复，更新 `skills/econ-paper/` 下 5 个脚本、3 份参考文档、`assets/profile.example.json` 与 `SKILL.md`，并把 `office-docx` 的表述改为平台通用说法；技能名、插件结构和配置路径不变。注意 `fill_template.py` 现在遇到未匹配的 Markdown 章节会返回退出码 1（仍写出 docx 供排查），并新增可选参数 `verify_numbers.py --strict-columns` 及 `tables.json` 的 `columns`/`model_map` 字段。

## 分发包更新

1. 用新版本目录替换旧包（或解压新 zip 到新目录）；
2. 在 **Plugins → Add plugin** 选择新目录，或调用：
   `plugin_manager({ action: "install_bundle", target: "绝对路径" })`；
3. 检查安装结果的 `application` 字段：`applied` 才表示生效；`restart-required` 时重启 DSH。

`install_bundle` 对已安装的同 spec 返回 `already-installed`，不会重新加载；此时用 `set_plugin` 触发重组合，或换一个新目录/版本安装。

## 从 `@local/econ-skills` 迁移

旧本地包与 `dsh-econ-paper` 注册同一批技能名。迁移时先安装并启用新包，确认技能正常后再移除旧 bundle，避免两个提供方同时存在。

## 回滚

保留上一个版本的包目录，重新安装旧目录即可。技能包自身不修改用户数据；回滚只影响技能正文与脚本。

## 版本记录

见 `CHANGELOG.md`。
