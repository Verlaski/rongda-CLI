<div align="center">

<img src="./banner.svg" width="100%" alt="Rongda · MCP + CLI">

</div>

# Rongda Agent · 荣大智慧云文档助手

**你不再需要从荣大智慧云手动下载文稿，发送给 Agent 修改，再将修改后的文件上传回荣大智慧云。**

现在，无需打开荣大智慧云桌面客户端，Agent 就可以直接在「项目文档」中查找、读取和下载文件，甚至可以像你在客户端中使用「本地编辑」功能一样，申请本地编辑锁，在本机完成文稿修改后，将修订稿上传至原文件位置，生成新版本并自动解锁。

整个过程都可以在你与 Agent 的对话中完成。

<div align="center">

[![下载 Rongda Agent v1.5.14](https://img.shields.io/badge/下载-v1.5.14-1665D8?style=for-the-badge&logo=github)](https://github.com/Verlaski/rongda-agent/releases/download/v1.5.14/rongda-agent-1.5.14.zip)
[![License Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-2563EB?style=for-the-badge)](./LICENSE)
![Python 3.11 / 3.12](https://img.shields.io/badge/Python-3.11%20%7C%203.12-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Windows 和 macOS](https://img.shields.io/badge/Windows-macOS-087F79?style=for-the-badge)

</div>

[开始使用](#开始使用) · [本次更新](https://github.com/Verlaski/rongda-agent/releases/tag/v1.5.14) · [客户端功能对照](./docs/USER_GUIDE.md#客户端功能对照) · [终端安装](#终端安装)

## 关于 Rongda Agent

Rongda Agent 希望让智能体真正融入投行项目组现有的文档协作流程。

通过为智能体提供 MCP 和 CLI 工具，Rongda Agent 将荣大智慧云的项目文档管理接口接入 AI 助手，使其能够在当前登录账号的权限范围内，直接访问项目资料、管理文件、参与文稿修订和版本协作。

结合 Agent 自身的文档处理、数据分析及其他专业技能，可以进一步完成招股说明书更新、问询回复修订、底稿核查、财务数据一致性检查等工作，并将工作成果直接回传至荣大智慧云。

针对投行日常工作中高频、重复且涉及多人协作的文档操作，Rongda Agent 还做了专门的优化。

## 核心功能

### 🔒 本地编辑与自动解锁

Agent 可以主动申请荣大智慧云的本地编辑锁，在编辑期间保留文件的占用状态，无需打开 Word、Excel 等前台应用窗口。

修改完成后，Agent 会再次检查云端版本及锁定状态，上传修订稿、生成新版本并释放本地编辑锁，同时核验上传结果。如果原文件版本或锁定状态发生变化，则停止提交并保留本地修订稿。

![单份文件编辑完成，V3 更新至 V4，新版已核验，文件未锁定](./docs/images/local-edit.png)

<sub>本页卡片由 v1.5.14 的实际界面根据测试项目记录生成。项目、文件标识和本机路径已脱敏。</sub>

### 📚 多文件同时修改与联动更新

支持同一项目下多份文稿同时申请本地编辑锁、下载、修改及回传。

对于招股说明书、一轮问询回复、二轮问询回复等需要同步更新的文件，Agent 可以一次性取得多份原稿，结合相同的数据来源进行联动修改，并在完成后分别上传、填写修订说明、核验版本及释放文件锁。

**开始编辑时**，卡片逐份列出原版本和对应的本地副本。

![三份文件均已锁定，分别列出招股书、一反、二反的起始版本与本地副本](./docs/images/multi-ready.png)

**回传完成后**，卡片逐份显示原版本、新版本和锁状态。每份文件保留自己的版本历史。

![同一批三份文件的回传结果，逐份显示原版本、新版本和锁状态](./docs/images/batch.png)

如果只有部分文件提交成功，已成功的版本会保留。只需核对剩余文件，避免整批重复上传。

### ⏳ 智能排队编辑

当文件正在被其他项目组成员编辑时，Agent 可以在后台持续检查文件占用状态，待文件释放后尝试取得本地编辑锁。

等待期间，Agent 还可以先基于现有版本开展预编辑工作，待取得最新版本后，核对期间发生的变化，再将预先完成的修改迁移至最新稿。

支持三种等待方式。

- **Agent 等候编辑**　文件空闲后取得最新稿，由 Agent 继续修改。
- **本人接手编辑**　文件空闲后申请本地编辑锁，等待本人通过荣大客户端接手。
- **仅提醒**　文件空闲后发送通知，不主动占用文件。

![排队中的单份测试文件，当前选择由助手等候编辑、只改不传](./docs/images/queue.png)

默认等待 **3 小时**。取得本地编辑锁后，默认保留 **10 分钟** 等待接手，两项时长都可调整。排队期间电脑需要保持运行并联网。后台每 30 分钟复核云端版本。能否在当前对话中收到提醒，取决于 AI 助手是否支持以及卡片是否仍在运行。也可以随时查询排队进度。

### 🔍 项目文档检索与历史版本追溯

支持跨目录检索文件名称、正文、修改人及修改时间，直接定位项目资料。

Agent 可以读取当前版本及历史版本的文档内容，查询各版本的提交人、更新时间和操作日志，也可以一次性下载最近多个版本进行差异比对。

针对招股说明书等长篇文档，还支持关键词精确定位、上下文连续提取及密集命中片段合并，减少重复读取和 Token 消耗。

### 📂 批量上传、下载与文件管理

支持多文件并行下载、整个文件夹下载及目录结构保留，也支持将新增文件和已有文件的修订稿合并为一次批量上传任务。

此外，Agent 还可以完成新建目录、重命名、移动文件、手动锁定与解锁、文件收藏、设置更新提醒、历史版本还原及回收站恢复等操作。

**上传前如何把关？** 明确要求上传且目标清楚时，检查通过即提交。如果只想核对清单，可以要求“仅预检”。普通上传遇到锁定、版本变化或同名冲突会停止。操作日志可逐份填写，最多 50 字，不支持表情等扩展字符。

**手动锁定和本地编辑有什么区别？** 手动锁定只限制文件修改，不会下载原稿。使用本地编辑时，工具管理这次编辑所用的锁。手动解锁不能代替结束本地编辑。同一账号也能在桌面端接手，建议同一份原件只交给一端修改。

## 开始使用

1. **安装**　下载 [Windows 和 macOS 通用安装包](https://github.com/Verlaski/rongda-agent/releases/download/v1.5.14/rongda-agent-1.5.14.zip)，解压后按[终端安装](#终端安装)运行一次安装器，重新加载 AI 助手的荣大连接器。
2. **登录**　在对话里输入“登录荣大”，用荣大智慧云 App 扫码并在手机上确认。已登录时可直接使用。
3. **选择文件**　回复“已登录”查看有权限访问的组织和项目。可从目录选择文件，也可直接提供文件地址。支持交互卡片的助手会在对话中展示操作结果。

**已有用户升级**　对 AI 助手说“把荣大 Agent 更新到最新正式版”。完成后重载荣大连接器并打开新对话。若有正在进行的编辑或排队任务，请先完成或取消。

[查看完整用户指南](./docs/USER_GUIDE.md) · [查看 v1.5.14 更新说明](https://github.com/Verlaski/rongda-agent/releases/tag/v1.5.14)

<sub>独立开发的第三方工具，非荣大官方出品。访问范围以当前登录账号的权限为准。</sub>

---

## 接入方式

一个安装包包含两种入口。日常对话优先使用 MCP，支持 MCP Apps 的客户端可展示交互卡片。脚本批处理可使用 CLI，结果以 JSON 返回。两种方式共用本机登录、项目缓存和下载任务。选择先预检时，后续提交使用发起预检的同一入口。

- [MCP 帮助中心](./docs/MCP_HELP.md) · [Agent 操作指引](./SKILL.md) · [用户指南](./docs/USER_GUIDE.md)
- 本地帮助可用 `rongda_help(topic="route")`、`rongda_help(topic="batch")` 或 `rongda_help(topic="recover")`。安装目录下的 `scripts/user-guide.html` 可以离线打开。
- 目录、历史和部分批量操作支持 `brief=true` 或 `--brief`。续读正文时沿用 `read_id` 和 `next_offset`，版本变化时停止。
- 批量上传最多同时传输 4 份。存储服务返回整文件 CRC64 时会核对，校验不符停止登记，缺少校验值时标记为 `unavailable`。
- 本地编辑会在持锁期间预传内容，确认版本与锁后，释放本次锁并立即登记新版。这是两个相邻请求，提交后需要回读核验。

## 终端安装

准备 Python 3.11 或 3.12（推荐 3.12）和系统 `curl`。在解压目录执行一条命令。

**Windows · PowerShell**

```powershell
[Console]::OutputEncoding=$OutputEncoding=[System.Text.UTF8Encoding]::new($false)
.\install.ps1
```

**macOS · Terminal**

```sh
sh install.sh
```

安装器把技能和虚拟环境放在 `~/.agents/skills/rongda-cli`。可加 `--target 自定义路径` 指定其他技能目录。需要手动发现技能的宿主，请将安装目录加入技能搜索范围。

- **自动注册**　仅识别到 Codex CLI 时自动注册。也会检测现有的 Cursor 和 Antigravity 标准 JSON 配置文件。发现多个宿主时，请指定目标。
- **指定宿主**　使用 `--host codex`，或 `--config "配置文件绝对路径"` 合并到 `mcpServers` 格式的 JSON。要替换已有 rongda 入口，明确加 `--replace`。
- **手工配置**　使用 `--host manual` 只输出 MCP 启动配置，不写宿主。宿主是否渲染面板由其 MCP Apps 支持情况决定。
- **独立运行**　在安装目录，用 Windows 的 `.venv/Scripts/python.exe` 或 macOS 的 `.venv/bin/python` 执行 `-X utf8 scripts/rongda.py start`。以下为脚本子命令。

| 常用命令 | 用途 |
| --- | --- |
| `doctor` · `start` | 检查依赖、查看登录状态和使用引导 |
| `whoami` · `whoami --projects` | 核验身份和组织，加参数后同时列出项目 |
| `projects <组织ID>` · `list <组织ID> <项目ID>` | 目录默认每页 15 项，加 `--detailed` 查看完整字段 |
| `versions <地址>` · `download <地址> --version V2` | 查看版本记录、下载指定版本 |
| `search <组织ID> <项目ID> --content 关键词` | 跨目录搜索正文 |
| `download <地址> --recent 2` | 取回最近两版，包含当前版本 |
| `download <地址> --versions V2 V5` | 指定多版，按版本号另存到同一新目录 |
| `download-folder <组织ID> <项目ID> <目录ID>` | 下载当前文件夹及子目录 |
| `read <地址> --keyword 每股收益` | 在单份文档里查关键词，加 `--version V2` 可查历史版 |
| `download-many <地址一> <地址二> --brief` | 一次下载多份原件，最多三份并行 |
| `edit wait <地址一> <地址二>` | 等候整组空闲，加 `--mode notify` 只提醒 |
| `edit begin <地址一> <地址二>` | 为云端原件申请本地编辑锁，返回可编辑的本地路径 |
| `edit commit <会话编号> --remark "修订说明"` | 保存关闭后回传并逐项核验 |
| `edit abort <会话编号>` | 放弃回传，保留本地副本，核对后尝试释放本次锁 |
| `manual batch` · `manual recover` · `manual cli` | 离线查看批量处理、中断恢复与命令参考 |
| `prepare <地址> <本地文件> --submit` | 更新已有文件，保留历史版本 |
| `upload <组织ID> <项目ID> <本地路径> --parent <目录ID> --submit` | 首次上传文件或文件夹 |
| `upload-many <组织ID> <项目ID> @清单路径 --submit` | 整批检查通过后并行上传 |
| `doctor --online <组织ID> <项目ID>` | 只读检查在线查询能力 |
| `logout` · `switch_account` | 退出登录、切换账号 |

`prepare`、`upload`、`upload-many` 省略 `--submit` 即只做预检。编辑会话使用独立的 `edit commit` 提交。具体用法可查[本地帮助](./docs/MCP_HELP.md)，或在安装目录打开 `scripts/user-guide.html`。

## 在线更新与版本检查

- 完整包使用 `update_rongda` 或 `scripts/rongda.py update --check` 检查 GitHub 最新正式版。运行 `scripts/rongda.py update` 可升级当前安装。升级会校验 SHA-256 和版本，保留宿主配置、共享登录和旧文件备份。
- 分别核对磁盘安装版本、当前运行版本和 GitHub 最新正式版。磁盘已更新而进程仍运行旧版时，重载对应连接器即可。CLI 只报告当前 CLI 进程。
- v1.5.9 和 v1.5.10 完整包可以直接在线升级。v1.5.7 或 v1.5.8 的 Windows 用户建议在终端执行 CLI 更新。v1.5.6 及更早版本请使用完整安装包。源码检出目录仍用 Git 更新。
- 自检默认每项限时 30 秒，设置 `RONGDA_CHECK_TIMEOUT` 可延长秒数，设为 `0` 可关闭超时。本地版本领先时不会自动降级。

## 常见问题

<details>
<summary><b>登录后会读取我的项目文件吗？</b></summary>

登录后只预取组织和项目清单，最多同时查询 5 个组织。清单在本机暂存，5 分钟内可重复使用完整清单，退出或换号时清理。需要最新清单时运行 `whoami --refresh`。查询失败的组织会单独标明。查看文档内容需另行发出指令。

</details>

<details>
<summary><b>登录凭据保存在哪里？</b></summary>

扫码页只监听本机回环地址。凭据保存在 Windows 凭据管理器或 macOS 登录钥匙串中。从 v1.5.9 开始，同一系统用户使用 `Rongda/web` 共享登录。首次使用自动迁移可识别的旧登录，旧记录保留用于回退。若旧 MCP 和 CLI 登录的账号不同，先选定来源，再执行 `whoami --migrate-from mcp` 或 `whoami --migrate-from cli`。请同时升级并重启各入口，旧预检需重做。新版退出时会请求服务端注销，清理共享登录，不会自动重新导入旧记录。

MCP 的预检只保留在当前服务进程内，CLI 按安装路径保存预检。多个宿主共用同一 CLI 安装时，可为各宿主分别设置不同且稳定的 `RONGDA_REVIEW_SCOPE`。

</details>

<details>
<summary><b>二维码失效了怎么办？</b></summary>

在原页面点击「刷新二维码」。如果本机登录服务已经关闭，回到 Agent 对话界面重新发送「登录荣大」。

</details>

## 开源许可

Copyright 2026 Verlaski

Rongda Agent 的原创代码和配套文档采用 [Apache License 2.0](./LICENSE)（`Apache-2.0`）。你可以按协议使用、修改和分发，包括商业使用。分发时请随附许可证，保留适用的版权和归属声明，并在修改过的文件中标明改动。

第三方依赖各自适用其原有许可证。本项目独立开发，非荣大官方出品。开源许可不授予荣大智慧云的商标使用权、服务访问权限或项目资料使用权。
