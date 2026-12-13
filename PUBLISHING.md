# 发布到 DSH 插件市场

插件市场（dsh-market / awesome-dsh-plugin）**没有上传接口**：上架 = 一个公开 GitHub 仓库 + 向 `awesome-dsh-plugin/awesome-dsh-plugin` 提一个条目 PR。可选再发一个 npm 包（市场据此显示下载量，并让 `dsh plugin add dsh-econ-paper` 直接可用）。

本目录已经是上架用的仓库形态，下面按顺序执行即可。

## 0. 前置条件

- 一个 GitHub 账号（仓库需为公开仓库，且**创建满 24 小时**后才会通过 CI）。
- （推荐）一个 npm 账号，用于 `npm publish dsh-econ-paper`。
- 已安装 Git（本机当前没有），或改用 GitHub 网页上传 / REST API。

## 1. 填入你的 GitHub 账号

把下面文件里的 `OWNER` 换成你的 GitHub 用户名（仓库名固定用 `dsh-econ-paper`）：

- `submission/awesome-dsh-plugin.yml` 的 `url` 与 `name`
- `README.md` 的 `dsh plugin add github:OWNER/dsh-econ-paper`
- `docs/DETAIL.md` 的同一行

并在 `package.json` 里补上（npm 包与仓库的关联就靠它）：

```json
"repository": {
  "type": "git",
  "url": "git+https://github.com/OWNER/dsh-econ-paper.git"
}
```

## 2. 本地自检

```powershell
cmd /c "npm.cmd pack --dry-run"      # 看打包清单是否完整（index.js、cordis.patch.yml、skills、locale、docs、icon.svg）
dsh plugin add .                      # 或在桌面端 Plugins → Add plugin 选择本目录
```

装好后开一个新会话，说「用 econ-paper 排个版」，确认技能能被点名加载。

## 3. 建仓库并推送

```powershell
git init
git add -A
git commit -m "dsh-econ-paper 1.0.0"
git branch -M main
git remote add origin https://github.com/OWNER/dsh-econ-paper.git
git push -u origin main
```

没有 Git 时：在 GitHub 网页新建空仓库 `dsh-econ-paper`，用网页的 **Add file → Upload files** 把这个目录（除 `node_modules`、`dist`、`*.tgz`）拖进去提交。

推送后在仓库 **About** 里加 topic：`dsh-plugin`。

## 4. 发 npm 包（推荐，可选）

```powershell
cmd /c "npm.cmd login"               # 浏览器登录，或设置 NPM_TOKEN
cmd /c "npm.cmd publish --access public"
```

发布后**必须核对产物**，不要只看 `npm publish` 的回显：

- `https://registry.npmjs.org/dsh-econ-paper` 的 `dist-tags.latest` 等于 `1.0.0`；
- 同一响应里的 `dist.tarball` 能下载；
- 新包名偶尔会先出现 `0.0.0-stage` 占位或 tarball 短暂 404，等几分钟或重发一次同版本。

市场侧另有已知行为：`dsh plugin add` 通过 pnpm 解析，**默认不装发布不足 24 小时的最新版**；要立刻验证请写版本号 `dsh plugin add dsh-econ-paper@1.0.0`。

不发 npm 也能上架，只是市场不显示下载量，安装命令是 `github:OWNER/dsh-econ-paper`。

## 5. 提条目 PR

awesome-dsh-plugin 的列表是**一个插件一个 YAML 文件**，放在 `data/plugins/`，文件名由 URL 决定：

```
data/plugins/OWNER__dsh-econ-paper.yml
```

内容就是本目录的 `submission/awesome-dsh-plugin.yml`（改好 OWNER 后直接复制过去）。PR 只加这一个文件，不要手改 README——README 由 CI 重新生成。

- 分类用 `skill`（技能类插件）。
- 一个 PR 最多 3 条条目。
- CI 会检查 `dsh.bundle`、仓库年龄、文件名与 URL 是否一致；维护者还会读代码核对描述，所以 `description` 里不要写超出实现的承诺。

合并通常在一天内完成，网站与市场目录自动重建，之后在 dsh-market 里就能搜到 `dsh-econ-paper`。

## 6. 发版后

- 升 `package.json` 的 `version`，在 `CHANGELOG.md` 记一条；
- 打 tag：`git tag v1.0.1 && git push --tags`；
- 重新 `npm publish`；
- 仓库根放（可选）`screenshots.json` 与 `assets/icon.png`，市场卡片会用它们；截图路径相对该文件。

## 附：本地分发（不上架）

```powershell
cmd /c "npm.cmd pack"                # 生成 dsh-econ-paper-1.0.0.tgz
dsh plugin add .\dsh-econ-paper-1.0.0.tgz
```

这条路径不会让它出现在公共插件市场里，只适合自己或团队内部使用。
