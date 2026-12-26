<div align="center">

<img src="./banner.svg" width="100%" alt="Rongda · MCP + CLI">

</div>

# Rongda Agent · 荣大智慧云文档助手

用 AI 修改荣大里的文件，通常要先找原稿、确认有没有人占用、下载到本地，改完再找回原目录上传，最后检查版本号和锁状态。

**有了 Rongda Agent，你可以在 AI 助手里直接修改荣大云端的项目文档。** 你指定文件、修改依据和是否回传，AI 助手负责改稿，Rongda Agent 负责取回原件、管理本地编辑锁、上传新版本并核验结果。也可以单独查资料、下载文件或核对历史版本。

<div align="center">

[![下载 Rongda Agent v1.5.14](https://img.shields.io/badge/下载-v1.5.14-1665D8?style=for-the-badge&logo=github)](https://github.com/Verlaski/rongda-agent/releases/download/v1.5.14/rongda-agent-1.5.14.zip)
[![License Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-2563EB?style=for-the-badge)](./LICENSE)
![Python 3.11 / 3.12](https://img.shields.io/badge/Python-3.11%20%7C%203.12-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Windows 和 macOS](https://img.shields.io/badge/Windows-macOS-087F79?style=for-the-badge)

</div>

[开始使用](#开始使用) · [本次更新](https://github.com/Verlaski/rongda-agent/releases/tag/v1.5.14) · [客户端功能对照](./docs/USER_GUIDE.md#客户端功能对照) · [终端安装](#终端安装)

## 修改一份文件时，自动申请本地编辑锁

和在荣大客户端选择 **「本地编辑」** 一样，开始改稿前先确认文件空闲，申请本地编辑锁。其他项目成员可以看到这份文件正在编辑中。

1. **取稿**　核对云端文件和版本，取得本地编辑锁后下载完整原件。AI 助手在本机副本上修改，不必打开 Word 窗口。
2. **回传**　如果你要求上传，提交前会再次核对原版本和本次锁。版本已变或锁已丢失时，停止提交并保留本地稿。
3. **核验**　回传后检查新版是否登记成功、文件是否已解锁。内容未变时只释放本次锁，不新增版本。

下图中，文档已从 **V3 更新到 V4**。“新版已核验”表示云端已登记新版，“未锁定”表示核验时文件已空闲。

![单份文件编辑完成，V3 更新至 V4，新版已核验，文件未锁定](./docs/images/local-edit.png)

<sub>本页卡片由 v1.5.14 的实际界面根据测试项目记录生成。项目、文件标识和本机路径已脱敏。</sub>

## 同时修改多份文件，逐份核对结果

招股书、一反、二反需要同步修改时，可以一次选定同一项目下的多份原件。工具先检查整组文件，全部取得本地编辑锁并下载完成后，AI 助手再开始修改。

**开始编辑时**，卡片逐份列出原版本和对应的本地副本。

![三份文件均已锁定，分别列出招股书、一反、二反的起始版本与本地副本](./docs/images/multi-ready.png)

**回传完成后**，每份文件仍保留自己的版本历史，也可以分别填写修订说明。下图中，招股书和一反从 V2 更新到 V3，二反从 V1 更新到 V2。三份均已核验并解锁。

![同一批三份文件的回传结果，逐份显示原版本、新版本和锁状态](./docs/images/batch.png)

如果只有部分文件提交成功，已成功的版本会保留。只需核对剩余文件，避免整批重复上传。

## 文件被占用时，选择等待方式

无需反复刷新目录。开启排队后，本机会检查文件是否空闲。多份文件一起排队时，等整组空闲后再尝试取得本地编辑锁。

| 你希望怎么处理 | 工具会做什么 |
| --- | --- |
| 只提醒我 | 检测到空闲后发送提醒，不锁文件。 |
| 我自己编辑 | 尝试取得本地编辑锁并短暂保留，等你用同一账号在荣大桌面端接手。 |
| 让 AI 助手继续改 | 等待时可先改独立副本。接手后取回最新稿，逐处核对并迁移改动，有冲突时由你决定。 |

默认等待 **3 小时**。取得本地编辑锁后，默认保留 **10 分钟** 等待接手，两项时长都可调整。下图选了“只改不传”，改完会保留本机副本并释放本次锁。

![排队中的单份测试文件，当前选择由助手等候编辑、只改不传](./docs/images/queue.png)

排队期间电脑需要保持运行并联网。后台每 30 分钟复核云端版本。能否在当前对话中收到提醒，取决于 AI 助手是否支持以及卡片是否仍在运行。也可以随时查询排队进度。

## 查资料、比版本和上传本地稿

| 业务操作 | 可以完成的工作 |
| --- | --- |
| 找文件 | 按文件名、正文、修改人和日期跨目录检索。也可以粘贴从卡片复制的文件地址，直接定位。 |
| 查正文 | 在当前稿或历史稿中定位关键词。相邻或重叠的摘录合并展示，连续的表格行按原顺序保留。扫描件中的图片文字需另行识别。 |
| 比较版本 | 查看每版的提交人、时间、大小和操作日志。需要核对具体改动时，可下载最近几版或指定版本，按版本号分别保存。 |
| 批量下载 | 多选文件时最多同时下载 3 份。下载整个文件夹时保留子目录结构。 |
| 上传已有修订稿 | 指定本地稿和对应的云端原件，沿用原文件名和版本历史。新增文件与更新已有文件可以合并为一批。 |
| 整理目录 | 新建目录、改名、移动、收藏、设提醒，以及从回收站恢复。 |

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
