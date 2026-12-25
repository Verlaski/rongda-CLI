<div align="center">

<img src="./banner.svg" width="100%" alt="Rongda · MCP + CLI">

# Rongda Agent · 荣大智慧云 MCP 与 CLI

**在 Agent 对话里查项目、读底稿、下载历史版本，一句话批量上传新文件和修订稿。**

[![下载 Rongda Agent v1.5.10](https://img.shields.io/badge/下载-v1.5.10-1665D8?style=for-the-badge&logo=github)](https://github.com/Verlaski/rongda-agent/releases/download/v1.5.10/rongda-agent-1.5.10.zip)
[![License Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-2563EB?style=for-the-badge)](./LICENSE)
![Python 3.11 / 3.12](https://img.shields.io/badge/Python-3.11%20%7C%203.12-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Windows 和 macOS](https://img.shields.io/badge/Windows-macOS-087F79?style=for-the-badge)

[对话卡片](#对话卡片) · [快速上手](#快速上手) · [在线更新](#在线更新) · [使用示例](#使用示例) · [版本管理](#版本管理) · [终端安装](#终端安装) · [Agent 指南](./SKILL.md) · [开源许可](#开源许可)

<sub>独立开发的第三方工具，非荣大官方出品。一个安装包提供 MCP 交互面板和独立命令行。</sub>

</div>

## 对话卡片

在支持 MCP Apps 的 Agent 里，直接在对话中选项目、找文件、查版本。以下是用真实面板和**虚构数据**离线渲染的示例。试用时请把项目名和文件名换成自己的。

### 打开项目目录

> 打开远帆科技 IPO 项目的「二轮问询回复」目录，看看哪些文件正在被占用。

![项目文件列表，选中文档后可以下载、查看历史版本或查询锁定状态](./docs/images/files.png)

点击文件夹进入下一级，选中文件可复制地址、下载或查看版本。右上角的筛选框只搜索当前页。

<details>
<summary><b>查看全部项目</b> · 按组织分组，搜索项目名称</summary>

> 列出我能访问的全部项目，按组织分组展示。

![按组织浏览和筛选项目的 MCP App 卡片](./docs/images/projects.png)

</details>

<details>
<summary><b>追溯版本</b> · 查看修改人、操作日志和时间</summary>

> 查一下《二轮问询回复.docx》最近三版分别是谁提交的，展示操作日志。

![文件历史版本卡片，显示 V8、V7 和 V6 的操作日志及下载入口](./docs/images/versions.png)

</details>

<details>
<summary><b>上传前核对</b> · 检查两端路径、版本变化和修订说明</summary>

> 用本地《二轮问询回复_修订稿.docx》更新云端《二轮问询回复.docx》，修订说明写“补充主要客户访谈结论”。先给我看预检，等我确认。

![上传预检卡片，显示当前 V8、预计 V9、两端路径、操作日志和实时锁状态，尚未上传](./docs/images/preview.png)

只有要求先预览时才会显示待确认卡片。此处为旧版界面示例，v1.5.10 不再自动添加工具名前缀。

</details>

## 快速上手

**1. 安装**　[下载 Rongda Agent v1.5.10（ZIP）](https://github.com/Verlaski/rongda-agent/releases/download/v1.5.10/rongda-agent-1.5.10.zip)，解压后按[终端安装](#终端安装)运行一次安装器，然后重新加载 Agent。

**2. 登录**　在对话里发送 **「登录荣大」**。已登录可直接使用。支持 MCP Apps 的宿主可在面板内扫码，CLI 使用本机浏览器页面。用荣大智慧云 App 扫码并在手机上确认。

**3. 选项目**　回到对话，回复 **「已登录」**。Agent 会核验身份，按组织列出项目。直接说想打开哪个项目即可。

| 日常任务 | 默认入口 |
| --- | --- |
| 浏览目录、历史版本、上传结果 | MCP，宿主支持时显示可点击卡片 |
| 本地批处理、脚本分析、未接入 MCP 的宿主 | CLI，输出可供脚本读取的 JSON |

两种入口共用登录、项目缓存和下载任务。选择先预览时，后续提交须使用同一入口。结果不明确时先回读，不自动重传。

<details>
<summary><b>查看扫码登录页面</b> · 示例二维码无法登录</summary>

<img src="./preview.png" width="100%" alt="本机扫码登录页，中央为示例二维码，底部标明凭据保存位置和第三方身份">

</details>

## 在线更新

版本检查会分别列出**磁盘安装版本、当前运行版本、GitHub 最新正式版**。如果磁盘已更新但运行版本仍旧，请重启荣大 MCP 并开启新对话，无需重复安装。通过 CLI 查询时，运行版本指该 CLI 进程。要核实某个 Agent 正在运行的版本，请在该 Agent 里使用荣大 MCP 检查更新。

从 v1.5.9 可直接在线升级至 v1.5.10。


从未打补丁的 v1.5.7 或 v1.5.8 升级时，Windows 用户建议从终端运行下方 CLI 更新命令，避免旧版自检等待 MCP 输入。v1.5.9 起自检使用独立输入，每项默认限时 30 秒。环境变量 `RONGDA_CHECK_TIMEOUT` 可调大秒数，设为 `0` 可关闭自检超时。

对 Agent 说 **“检查荣大 Agent 有没有新版本”**。需要升级时再说 **“把荣大 Agent 更新到最新正式版”**。也可用本安装目录的虚拟环境运行 `scripts/rongda.py update --check` 或 `scripts/rongda.py update`。

- v1.5.6 及更早版本请先下载本页完整包，运行安装器一次。已具备更新入口的独立安装可以直接升级。源码仓库仍使用 Git 更新。
- 只获取 GitHub 最新正式版，验证完整包 SHA-256 和版本号后更新。保留宿主配置、登录和原文件备份。升级完成后重载 MCP 并开启新对话。
- 本地版本领先时不会自动降级。新版安装器和更新器会在本机记录安装方式和时间。旧版未记录的来源保持未知。

## 使用示例

| 想做什么 | 直接对 Agent 说 |
| :--- | :--- |
| **查目录** | 打开星河项目的根目录，列出所有文件夹。 |
| **读底稿** | 读一下《采购说明.docx》，摘出关于供应商变动的段落。 |
| **查版本** | 列出这份文件最近三版的提交人、时间和大小。 |
| **全文检索** | 在整个项目的正文里搜索“重大重组”，列出命中文件的完整路径。 |
| **下载目录** | 把研发费用核查文件夹下载到本机，保留子目录。 |
| **批量上传** | 把新增的《发票清单.xlsx》和修订的《采购说明.docx》一起上传。 |
| **首次上传** | 把本地资料目录上传到指定项目，先展示新增清单。 |
| **下载旧稿** | 把 V2 和最新版都下载到本机，保留两份。 |
| **查占用** | 这份文件现在是谁在编辑？ |
| **手动锁定** | 帮我锁定这份文件，先不要改动它。 |
| **更新版本** | 用本地的《采购说明修订稿.docx》更新云端的《采购说明.docx》。 |

也可以从文件列表复制 `rongda://` 地址直接指定文件。同名组织或项目可用编号区分。

## 版本管理

**明确要求上传时，检查通过即提交，无需再次确认。** 如果想先核对路径和版本，请说“先预检，等我确认后再上传”。

> **你**　用修订稿更新《采购说明.docx》，这次补充了主要供应商的采购数据。
>
> **Agent**　已上传并核验《采购说明.docx》**V3 → V4**，V3 仍可下载。操作日志为“补充主要供应商的采购数据”。

- **版本与锁**　提交前核对账号、路径、文件内容、云端版本与锁状态。版本变化或锁定时停止，不自动覆盖新版本。
- **操作日志**　用 `--remark` 写修订说明，批量清单可逐项填 `remark`。最多 50 字，部分表情计 2 字。超长在上传前提示精简，不自动加工具名前缀。留空默认写“新增文件”或“上传修订稿”。
- **批量上传**　支持混合新增与更新。预检发现冲突时整批停止。通过后最多并行传输 4 个文件。部分失败时保留成功项，逐项核实。
- **传输校验**　核对存储返回的整文件 CRC64，不匹配时停止登记，缺少校验值时标记为 `unavailable`。
- **锁定时**停止上传。手动锁不会打开 Office，只能解除本人设置的手动锁。编辑占用不能通过手动解锁解除。
- **首次上传**支持文件和目录。同名时停止。已存在的文件仍通过追加版本更新。历史还原会保留版本记录。
- **操作边界** 支持改名、同项目移动、收藏、备注、提醒和回收站恢复。复制受服务端限制，尚未完整验证。仅允许普通文件或空目录移入回收站。暂不开放永久清空、创建外发链接和原生 Office 编辑。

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
| `prepare <地址> <本地文件> --submit` | 更新已有文件，保留历史版本 |
| `upload <组织ID> <项目ID> <本地路径> --parent <目录ID> --submit` | 首次上传文件或文件夹 |
| `upload-many <组织ID> <项目ID> @清单路径 --submit` | 整批检查通过后并行上传 |
| `doctor --online <组织ID> <项目ID>` | 只读检查在线查询能力 |
| `logout` · `switch_account` | 退出登录、切换账号 |

上述上传命令去掉 `--submit` 即只做预检。完整参数和预览流程见 [SKILL.md](./SKILL.md)。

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
