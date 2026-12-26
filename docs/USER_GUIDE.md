# 荣大智慧云操作指南 · v1.5.14

## 本地编辑与手动锁定

在荣大客户端选择「本地编辑」时，文件会显示为正在编辑。将同一操作交给 AI 助手后，工具会核对版本、申请本地编辑锁，再下载完整原件。助手直接处理本机副本，无需打开 Word。

| 要处理的内容 | 操作方式 |
| --- | --- |
| 云端原件 | 取得本地编辑锁后再修改。明确要求回传时，提交前核对版本和本次锁，完成后查看新版本及解锁状态。 |
| 只读材料或独立草稿 | 直接下载副本，不占用云端原件。 |
| 已经改好的本地稿 | 指定原文件及其基准版本后上传。遇到锁定或版本变化会停止。 |
| 暂时限制修改 | 手动锁定。只有本人明确要求才解除本人设置的手动锁。 |

## 多份文件一起处理

- **同时修改**　同一项目下可一次选择多份原件。整组准备好后再改。提交时逐份核验，未修改的文件只释放本次锁。
- **批量下载**　最多三份同时下载，分别保存。暂停后已开始的文件会继续核验。
- **批量上传**　一个清单可以同时包含修订稿和新增文件。整批检查通过后才开始上传，分别报告成功和待核实项。

同一账号也可能在桌面端接手。改稿途中发现版本或锁发生变化，会保留本地修改供核对。部分文件已提交时，先核查剩余文件，避免重复提交。

## 文件已被占用

| 等待方式 | 检测到空闲后 | 接手方式 |
| --- | --- | --- |
| 只提醒 | 发送提醒，不锁文件 | 自行决定是否进入编辑。收到提醒时文件可能已被其他人占用。 |
| 本人接手 | 尝试取得本地编辑锁并保留 | 确认交接后，用同一账号在桌面端打开本地编辑，保存关闭后核对版本及锁。 |
| AI 助手接手 | 取回最新稿并等待接手 | 助手核对预改稿与最新稿后继续，明确要求回传才提交。 |

排队时可先基于现有版本改一份独立副本。正式接手后对照原稿、预改稿和最新稿迁移改动。同一处发生冲突时由用户决定。选择只改不传时，保留本地稿并释放本次锁。

默认等待 3 小时，可修改等待时长或设为不限时。取得本地编辑锁后默认保留 10 分钟，保留时长可调。到期会先核对锁再尝试释放，接手后由接手方结束编辑。

排队由本机后台定期查询，电脑需保持运行和联网。每 30 分钟复核云端版本，能否在原对话中提醒取决于客户端和活动卡片。关闭卡片后也可以主动查进度。升级、换号或关机前先处理未完成的占位。

## 检索和版本核对

按文件名、正文、修改人或日期检索项目资料。在已定位的文件里查关键词时，可以选择当前版或指定历史版，查看命中次数、原文位置和连续上下文。版本日志可以说明修订意图，需要了解具体文字变化时请另行比对两版原件。

## 客户端功能对照

下表的 O、P 是组织和项目编号，ID 是文件或目录的行编号。地址是工具返回的完整 rongda:// 文件地址，含版本。CLI 仅列子命令，例如在安装目录执行 `python scripts/rongda.py manual queue`，使用安装包对应的 Python 环境。

### 登录、项目和目录

| 客户端操作 | 操作目的 | MCP | CLI |
| --- | --- | --- | --- |
| 扫码登录 | 登录荣大 | login，面板内部用 qr_session | login |
| 当前账号、退出、切换 | 看看当前账号 | whoami / logout / switch_account | whoami / logout / switch_account |
| 选择组织和项目 | 列出我能访问的项目 | list_organizations / list_projects / list_all_projects | orgs / projects O / whoami --projects |
| 项目文档 | 打开项目根目录 | list_documents | list O P |
| 目录树 | 展开两层文件夹 | directory_tree | tree O P --depth 2 |
| 全项目搜索 | 按文件名和正文检索 | search_documents | search O P 文件名关键词 --content 正文关键词 |
| 属性和定位 | 这份文件放在哪个目录 | document_properties | stat O P ID / locate O P ID |
| 底稿视图 | 看底稿目录 | list_papers | paper O P |

目录筛选只看当前页。找不到时可要求跨目录检索，正文检索依赖荣大索引。底稿视图目前只读，编号与项目文档分开。MCP 和 CLI 共用本机登录，退出会影响其他共用该登录的入口。

### 打开、批量下载与版本历史

| 客户端操作 | 操作目的 | MCP | CLI |
| --- | --- | --- | --- |
| 阅读当前稿 | 读取当前稿正文 | read_document | read 地址 |
| 历史版本列表 | 核对每版的提交人和时间 | list_versions | versions 地址 |
| 读历史稿 | 看 V3 的正文 | read_version | read 地址 --version V3 |
| 另存只读副本 | 给我一份只读稿 | readonly_copy | readonly 地址 |
| 下载当前文件 | 下载这份文件到本地 | download_file / download_address | download 地址 |
| 下载特定版本 | 下载 V3 | download_version | download 地址 --version V3 |
| 准备比对 | 取最近两版，分别带版本号 | download_address | download 地址 --recent 2 |
| 整个文件夹 | 保留子目录下载整套材料 | download_folder | download-folder O P 目录ID |
| 多选下载 | 只取这三份 | download_selection | download-many 地址1 地址2 地址3 --background |
| 下载任务 | 看进度、暂停、继续、取消、重试 | download_jobs | jobs list，或 jobs 加 show / pause / resume / cancel / retry 及任务编号 |

历史时间取每版自己的更新记录，缺失显示横线。操作日志不代表实际正文差异。需要修订痕迹时另用文档比较工具。扫描件、旧 Office 格式等可能要先下载再处理。下载整项目请明确说“整个项目”，目录编号为 0。

### 协作、等待与编辑

| 客户端操作或新增能力 | 操作目的 | MCP | CLI |
| --- | --- | --- | --- |
| 查锁 | 谁在编辑 | file_status | status 地址 |
| 手动锁定 | 手动锁上，或解除我的手动锁 | lock_file / unlock_file | lock 地址 / unlock 地址 |
| 批量手动锁定 | 一起锁住这几份 | batch_file_lock | lock-many / unlock-many |
| 本地编辑锁 | 直接修改云端原件 | begin_edit | edit begin 地址1 地址2 |
| 保存关闭后回传 | 把修订结果传回去 | commit_edit | edit commit 会话编号 |
| 放弃、找回会话 | 这次先不传，保留草稿 | abort_edit / edit_status | edit abort 会话编号 / edit status |
| 等空闲 | 等同事改完再拿这两份 | wait_edit | edit wait 地址1 地址2 --mode edit |
| 边排队边预改 | 你先在副本改，别动原件 | prepare_edit_draft | edit draft 任务编号 |
| 改选项 | 改成只改不传 | adjust_edit_job | edit adjust 任务编号 --draft-only |
| 查队列 | 排到了吗 | list_edit_jobs | edit jobs |
| 接手 | 我现在接手，或你继续处理 | claim_edit_job | edit claim 任务编号 |
| 取消等待 | 不等了，取消占位 | cancel_edit_job | edit cancel 任务编号 |

手动锁定只限制修改。本地编辑会生成本机副本，不打开 Word。桌面端依靠关闭窗口触发回传，Agent 则明确提交或放弃。提交前会核对基准版本和锁；解锁和登记新版是相邻的两次请求，仍有竞争窗口。不要让同一账号的桌面端和 Agent 同时修改同一原稿。

### 上传、整理、回收站

已有本地修订稿时，直接指明本地文件和云端原件。只想先看清单就说“仅预检”。明确要求上传时检查通过即提交。操作日志最多 50 字，不含表情等扩展字符，填写实际改动即可。

| 客户端操作 | MCP 工具或操作名 | CLI |
| --- | --- | --- |
| 上传新版本 | upload_new_version | prepare 地址 本地路径 --submit |
| 上传文件或整棵新目录 | prepare_document_action 的 upload | upload O P 本地路径 --submit |
| 多份混合上传 | prepare_upload_batch | upload-many O P @清单路径 --submit |
| 确认或取消此前预检 | confirm_upload / decide_document_action | decide / decide-action |
| 新建单个或多个目录 | mkdir / mkdirs | mkdir / mkdirs |
| 重命名、剪切移动、复制 | rename / move / copy | rename / move / copy |
| 删除到回收站、恢复 | trash / restore | trash / restore |
| 还原指定版本 | revert | revert O P ID V3 |
| 添加或删除本人备注 | note / remove-note | note / remove-note |
| 收藏或取消 | favorite / unfavorite | favorite / unfavorite |
| 设置或关闭文件提醒 | watch / unwatch | watch / unwatch |

从新建目录到设置提醒，MCP 均使用 prepare_document_action 指定操作，展示影响后用 decide_document_action 确认。复制和删除限文件或空目录，恢复使用回收记录编号。还原会生成新版本。版本操作日志和文件备注分开。普通上传结果不明时先查版本，不要重新上传整批。

### 记录、通知与维护

| 目的 | MCP | CLI |
| --- | --- | --- |
| 操作日志、备注、分享记录 | document_records | activity / notes / shares |
| 查看收藏和回收站 | document_records | favorites / recycle |
| 查看本地手册 | rongda_help | manual index / manual human |
| 诊断 | check_project_api | doctor / doctor --online O P |
| 完整包检查和安装更新 | update_rongda | update --check / update |

下载任务重试会把失败的文件放回队列，尚未开始的文件也会继续下载。已完成的文件不会重复下载。

文件提醒订阅用于关注荣大事件。排队独立查询锁状态，因此同事没有修改内容就关闭文件，也可以检测到空闲。只读分享记录不会创建分享链接。项目聊天、成员管理、清空回收站、自动合并文稿和跨设备同步排队均不在本版范围内。

## 出现意外时

取锁途中发生中断后，回到原账号查询排队进度。取锁或取消状态持续两分钟没有心跳时，取消操作会核实进程是否已退出。任务结束和文件解锁要分开核实。


- **排队还没接手**　用任务编号查进度或取消。看到“取消中”继续核实，不能直接认定已解锁。
- **已经接手**　Agent 用会话编号查编辑状态或放弃；本人接手请在桌面端核实编辑窗口和锁。
- **云端已出现别人提交的新版**　先保留本机副本，核对差异。不能把旧稿改挂到新版本地址上直接覆盖。
- **批量部分成功**　先列出成功文件及版本，再查剩余项。不要把成功的文件再传一次。
