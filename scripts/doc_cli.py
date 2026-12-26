"""Argparse surface for the native document services."""

from doc_contract import ACTIONS, TYPES

RECORDS = ("activity", "notes", "shares", "recycle", "favorites")


def scope(cmd):
    cmd.add_argument("org", type=int, help="组织 ID")
    cmd.add_argument("project", type=int, help="项目 ID")


def paging(cmd, first):
    cmd.add_argument("--page", type=int, default=first, help=f"起始页 {first}")
    cmd.add_argument("--size", type=int, default=30, help="每页 1–100 条")


def register(commands):
    for op in ("search", "tree", "stat", "locate", "paper", *RECORDS, *ACTIONS):
        cmd = commands.add_parser(
            op,
            description="首次上传用 --submit 直接提交，否则仅预检。" if op == "upload" else "只生成预检，等待用户另行确认。"
            if op in ACTIONS
            else "只读查询。",
        )
        scope(cmd)
        if op == "upload":
            cmd.add_argument("--submit",action="store_true",help="自动预检通过即上传")
            cmd.add_argument("--remark",default="",help="文件版本操作日志正文，最多 50 字，目录上传共用")
        if op == "search":
            cmd.add_argument("name", nargs="?", default="", help="文件名关键词")
            for flag, desc in [
                ("content", "正文关键词"),
                ("since", "开始日期 YYYY-MM-DD"),
                ("until", "截止日期 YYYY-MM-DD"),
                ("editor", "修改人姓名片段或编号"),
            ]:
                cmd.add_argument("--" + flag, default="", help=desc)
            cmd.add_argument("--kind", choices=TYPES, default="")
            cmd.add_argument("--count", action="store_true")
            cmd.add_argument("--brief-path", action="store_true", help="保留父目录编号，跳过查询完整路径")
            paging(cmd, 0)
        if op in ("tree", "search", "paper", "upload", "mkdir", "mkdirs"):
            cmd.add_argument(
                "--parent", type=int, default=0, help="目录行 ID，默认根目录"
            )
        if op == "tree":
            cmd.add_argument("--depth", type=int, default=1)
        if op == "paper":
            paging(cmd, 0)
        if op in RECORDS:
            paging(cmd, 1)
        if op == "recycle":
            cmd.add_argument("--keyword", default="")
        if op not in (
            "tree",
            "search",
            "paper",
            "favorites",
            "recycle",
            "upload",
            "mkdir",
            "mkdirs",
        ):
            cmd.add_argument(
                "entry", type=int, help="还原时传回收记录 ID，其他操作传目录行 ID"
            )
        if op in ("copy", "move"):
            cmd.add_argument("dest_folder", type=int)
        if op in (
            "upload",
            "mkdir",
            "mkdirs",
            "rename",
            "note",
            "remove-note",
            "revert",
        ):
            cmd.add_argument(
                "value", help="本地绝对路径、新名称、备注文字、备注 ID 或历史版本 V1"
            )
    batch = commands.add_parser("upload-many",help="同项目多文件统一预检，通过后用 --submit 并行上传")
    scope(batch)
    batch.add_argument("--brief",action="store_true",help="只精简成功回执，完整保留异常")
    batch.add_argument("--submit",action="store_true",help="整批检查通过即上传")
    batch.add_argument("manifest",help="JSON 数组或 @本机清单路径，每项 local_file 加 target_folder 或 file_address")
    cmd = commands.add_parser("readonly")
    cmd.add_argument("address")
    cmd.add_argument("--version", default="")
    cmd = commands.add_parser("decide-action")
    cmd.add_argument("request_id")
    cmd.add_argument("decision", choices=["confirm", "cancel"])
    cmd.add_argument("reply", help="本次预检后用户回复原文")
    for op in ("download-many", "lock-many", "unlock-many"):
        cmd = commands.add_parser(op)
        cmd.add_argument(
            "addresses", nargs="+", help="同一项目的完整 rongda:// 文件地址"
        )
        if op == "download-many":
            cmd.add_argument("--brief", action="store_true",help="成功返回目录和各文件相对路径")
            cmd.add_argument("--background", action="store_true")
            cmd.add_argument("--dest", default="")
    cmd = commands.add_parser("jobs")
    cmd.add_argument(
        "action", choices=["list", "show", "pause", "resume", "retry", "cancel"]
    )
    cmd.add_argument("job_id", nargs="?", default="")
    cmd.add_argument("--page", type=int, default=1)


def run(a):
    import documents as docs, doc_actions as changes, doc_jobs as jobs
    from rdapi import check

    op = a.cmd
    if op == "jobs":
        return jobs.manage(a.action, a.job_id, a.page)
    if op == "download-many":
        return jobs.start(a.addresses, a.dest, a.background)
    if op in ("lock-many", "unlock-many"):
        return docs.locks(a.addresses, op == "lock-many")
    if op == "decide-action":
        return changes.decide(a.request_id, a.decision, a.reply, channel="cli")
    org, pid = a.org, a.project
    if op == "search":
        return docs.search(
            org,
            pid,
            a.name,
            a.content,
            a.kind,
            a.parent,
            a.since,
            a.until,
            a.editor,
            a.page,
            a.size,
            a.count,
            include_path=not a.brief_path,
        )
    if op == "tree":
        return docs.tree(org, pid, a.parent, a.depth)
    if op in ("stat", "locate"):
        return docs.details(org, pid, a.entry)
    if op == "paper":
        return docs.papers(org, pid, a.parent, a.page, a.size)
    if op in RECORDS:
        return docs.records(
            org,
            pid,
            op,
            getattr(a, "entry", 0),
            a.page,
            a.size,
            getattr(a, "keyword", ""),
        )
    if op == "upload-many":
        import json
        from pathlib import Path
        nonce=changes.reserve("cli")
        value=a.manifest
        if value.startswith("@"):
            value=Path(value[1:]).read_text(encoding="utf-8-sig")
        return changes.prepare(org,pid,op,value=json.loads(value),channel="cli",submit=a.submit,reservation=nonce)
    check(op in changes.ACTIONS, "未知命令")
    return changes.prepare(
        org,
        pid,
        op,
        getattr(a, "entry", 0),
        getattr(a, "dest_folder", getattr(a, "parent", 0)),
        getattr(a, "value", ""),
        channel="cli",submit=getattr(a,"submit",False),remark=getattr(a,"remark",""),
    )
