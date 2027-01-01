# dsh-econ-paper 安装说明（离线 / 团队分发）

这个包给 DeepSeek Harness（`dsh`）注册五个经济学论文技能：`econ-research`、`econ-literature`、`econ-data`、`econ-stata`、`econ-paper`。装好之后，任何新会话里直接点名技能就能用，不需要斜杠命令，也不用手工往 `~/.dsh/skills` 拷文件。

分发物：`dsh-econ-paper-1.0.6.tgz`（约 200 KB）。

## 1. 安装

### 桌面端（推荐）

**Plugins → Add plugin** → 选中 `dsh-econ-paper-1.0.6.tgz`（或解压后的 `package` 文件夹）→ 确认安装 → 按提示刷新页面。

### 命令行

```powershell
dsh plugin add C:\路径\dsh-econ-paper-1.0.6.tgz
```

也可以先解压再装目录：

```powershell
tar -xzf dsh-econ-paper-1.0.6.tgz
dsh plugin add .\package
```

### 让 DSH 代理代装

把 tgz 的绝对路径交给代理，让它调用：

```text
plugin_manager({ action: "install_bundle", target: "C:\\路径\\dsh-econ-paper-1.0.6.tgz" })
```

安装结果显示 `application: "applied"` 才算生效；`restart-required` 时重启 DSH。

## 2. 依赖

- DSH `0.3.0-rc.1` 及更新的 0.3.x，或 `0.4.0-rc.1` 及更新的 0.4.x（含 `0.4.0-rc.2`；包内 `engines.dsh` 已声明）。
- Python 3.9+（脚本用；Windows 上命令名 `python`，macOS/Linux 用 `python3`）。
- Stata 17+ **可选**：只有要让 `econ-stata` 真的跑回归时才需要；生成 do 文件、读日志、核数字不需要 Stata。
- Word 相关脚本需要 `python-docx` 和 `lxml`。DSH 自带的 Python 已经有；如果用自己的 Python，先 `pip install python-docx lxml`。

## 3. 配置（只配一次）

由使用者本人在用户配置目录创建 `~/.dsh/econ-skills.json`（Windows 是 `C:\Users\<你>\.dsh\econ-skills.json`），填入自己的邮箱/Stata 路径等；这些设置不随插件分发，插件源码中不含任何个人信息。文件名沿用旧名，不必改：

```json
{
  "email": "you@example.edu.cn",
  "stata_exe": "D:/Stata18/StataMP-64.exe",
  "openalex_api_key": "",
  "s2_api_key": "",
  "fred_api_key": ""
}
```

- `email`：OpenAlex / Unpaywall 的礼貌池要求真实邮箱，必填。
- `stata_exe`：只有让脚本自动启动 Stata 时才用。
- 其余 key 可留空。

## 4. 验证安装

开一个新会话，说任意一句：

- “用 econ-research 帮我规划一篇实证论文”
- “用 econ-paper 按这个 Word 模板排版”
- “用 econ-stata 写一个 reghdfe 基准回归 do 文件”

模型会自动加载对应技能。也可以在会话里调用 `skill` 工具，`name` 填 `econ-paper`，返回内容里的 `Base directory` 应指向已安装包内的 `skills/econ-paper`。

## 5. 更新与卸载

- 更新：拿到新版 tgz 后重复第 1 步（版本号不同，装完在 **Plugins** 里确认版本）。
- 卸载：**Plugins** 里找到 `dsh-econ-paper` → Remove。

## 6. 注意

- 知网检索/全文、国家统计局 `easyquery`、CSMAR/Wind 免登录抓取受登录与许可限制，技能只做导出文件解析与人工步骤引导，不绕过付费墙。
- Word 模板：封面/声明页/目录域/分节/末尾表格会保留；OMML 公式、复杂文本框、像素级直接格式可能仍需手工微调。
- 数值核验需要回归结果文件（`results.csv` 或日志）；没有结果文件只能做结构检查。

## 7. 想上公共插件市场？

dsh-market 是收录制，没有上传接口：需要公开 GitHub 仓库（且创建满 24 小时）+ 向 `awesome-dsh-plugin/awesome-dsh-plugin` 提交条目 PR。本目录已经按仓库形态准备好（`package.json` 带 `dsh.bundle`、`cordis.patch.yml`、MIT LICENSE、`submission/awesome-dsh-plugin.yml`、`scripts/publish-github.mjs`）；有 GitHub 账号后按 `PUBLISHING.md` 操作即可，也可以让 `scripts/publish-github.mjs` 在设置 `GITHUB_TOKEN` 后一键发布并提 PR。
