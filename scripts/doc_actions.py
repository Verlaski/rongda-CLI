"""Native mutations use immutable preflight data and a one-use, OS-protected decision."""

import hashlib
import json
from pathlib import Path
import re
import secrets
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import upload_core
import time

import accounts
import control
import documents as docs
from documents import BASE, node, project, verify
import platform_store as store
from folder_download import component, pages
from rdapi import UploadBlocked, operation_log, check, permission, pick, stage, version

from doc_contract import ACTIONS

CHANNEL = "mcp-" + secrets.token_hex(12)
_session = {}


def pending(channel, value=None, clear=False):
    """An MCP preflight stays in this process. CLI invocations share one OS slot."""
    if channel == CHANNEL:
        if clear:
            _session.clear()
        elif value is not None:
            _session.clear()
            _session.update(value)
        else:
            return dict(_session)
        return
    # Windows Credential Manager cannot hold long manifests. Keep the encrypted
    # payload in the CLI review database under a separate slot type.
    if store.WINDOWS and channel == "cli":
        import win32crypt
        folder = store.review_dir()
        folder.mkdir(parents=True,exist_ok=True)
        with closing(sqlite3.connect(folder / "review.db",isolation_level=None)) as db:
            db.execute("CREATE TABLE IF NOT EXISTS operations(slot INTEGER PRIMARY KEY,payload BLOB)")
            if clear:
                db.execute("DELETE FROM operations")
            elif value is not None:
                blob=win32crypt.CryptProtectData(json.dumps(value).encode(),"Rongda operations",None,None,None,1)
                db.execute("INSERT OR REPLACE INTO operations VALUES(1,?)",(blob,))
            else:
                row=db.execute("SELECT payload FROM operations WHERE slot=1").fetchone()
                return json.loads(win32crypt.CryptUnprotectData(row[0],None,None,None,1)[1]) if row else {}
        return
    service = store.REVIEW + "/operations/" + channel
    if clear:
        store.delete_secret(service)
    elif value is not None:
        store.write_secret(value, service)
    else:
        return json.loads(store.read_secret(service) or "{}")


def review_lock(channel):
    return control.mutex if channel == CHANNEL else store.session_lock()


def _clear_version(channel):
    # Both approval types share one ordering domain, even across CLI processes.
    if channel == CHANNEL:
        control.pending.clear()
    elif channel == "cli":
        if store.MAC:
            store.delete_secret(store.REVIEW)
        else:
            file = store.review_dir() / "review.db"
            if file.is_file():
                with closing(sqlite3.connect(file, isolation_level=None)) as db:
                    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='review'").fetchone():
                        db.execute("DELETE FROM review")


def invalidate(channel=CHANNEL):
    with review_lock(channel):
        _clear_version(channel)
        pending(channel, clear=True)


def reserve(channel):
    nonce = secrets.token_urlsafe(18)
    with review_lock(channel):
        _clear_version(channel)
        pending(channel, dict(nonce=nonce))
    return nonce


def consume_reservation(channel, nonce, record=None):
    """Caller holds review_lock. No lock is held during remote lookups."""
    check(pending(channel) == {"nonce": nonce}, "预检已被替换，请使用最新预检")
    pending(channel, record, clear=record is None)


def receipt(api, fid, mode="check"):
    home = store.state_dir()
    home.mkdir(parents=True, exist_ok=True)
    key = stamp([api.h["crmId"], api.h["orgId"], api.h["projectId"], fid])
    with closing(
        sqlite3.connect(home / "reminders.sqlite3", isolation_level=None)
    ) as db:
        db.execute("CREATE TABLE IF NOT EXISTS owned (key TEXT PRIMARY KEY)")
        if mode == "add":
            db.execute("INSERT OR REPLACE INTO owned VALUES (?)", (key,))
        elif mode == "remove":
            db.execute("DELETE FROM owned WHERE key=?", (key,))
        return bool(db.execute("SELECT 1 FROM owned WHERE key=?", (key,)).fetchone())


def header(api):
    return dict(sourceName="项目文档", projectName=api.project_name)


def destination(api, parent):
    if not parent:
        return []
    r = node(api, parent, True)
    check(not r.get("isLink") and not r.get("isTaskDir"), "不支持写入引用或任务目录")
    return docs.breadcrumb(api, parent, {parent: r})


def vacant(api, parent, name, kind):
    component(name)
    result = api.post(
        BASE + "checkSameNameDocInCreate",
        dict(
            projectId=int(api.h["projectId"]),
            parentId=parent,
            docName=name,
            docType=kind,
            docSource=0,
        ),
    )
    if not result or result["docName"] != name:
        raise UploadBlocked("NAME_CONFLICT","名称冲突或服务器要求改名，未执行")


def create_dir(api, parent, name):
    vacant(api, parent, name, 1)
    verify(api)
    result = api.post(
        BASE + "insert",
        dict(
            projectId=int(api.h["projectId"]),
            parentId=parent,
            docType=1,
            docId="",
            rfsId="",
            docName=name,
        ),
        **header(api),
    )
    r = node(api, int(result["id"]), True)
    check((r["docName"], r["parentId"]) == (name, parent), "目录未能核实")
    return r["id"]


def manifest(local):
    p = Path(local)
    check(
        p.is_absolute()
        and p.name
        and ".." not in p.parts
        and p.exists()
        and not p.is_symlink(),
        "需指定本机绝对路径，不能使用链接或磁盘根目录",
    )
    result = []
    for f in [p] + sorted(p.rglob("*")) if p.is_dir() else [p]:
        check(
            not f.is_symlink() and not getattr(f, "is_junction", lambda: False)(),
            "目录中含链接，停止导入",
        )
        component(f.name)
        check(not f.name.startswith(("~$", ".")), "请先移出临时文件、隐藏项或管理目录")
        key = str(f.relative_to(p.parent).as_posix())
        if f.is_dir():
            result.append(dict(path=key, folder=True))
        else:
            check(f.is_file() and f.stat().st_size > 0, "不支持空文件或特殊文件")
            with f.open("rb") as src:
                digest = hashlib.file_digest(src, "sha256").hexdigest()
            result.append(
                dict(path=key, folder=False, size=f.stat().st_size, digest=digest)
            )
    check(len({i["path"].casefold() for i in result}) == len(result), "同名冲突")
    return result


def first_file(api, parent, p, entry):
    name = p.name
    vacant(api, parent, name, 0)
    uid = int(api.h["userId"])
    pid = int(api.h["projectId"])
    upload_core.guard_new_upload(api, parent, p)
    with upload_core.snapshot(p, entry["digest"], entry["size"]) as (tmp, _, md5):
        verify(api)
        key, entry["crc64"] = stage(api, p, tmp)
    verify(api)
    common = dict(
        docName=name,
        docSize=entry["size"],
        projId=pid,
        updateBy=uid,
        docPath=key,
        xbType=0,
    )
    doc = api.post(
        "/doc/insert",
        dict(
            **common,
            parentId=parent,
            docSource=0,
            createBy=uid,
            docDescript=entry["remark"],
            validateName=False,
            docHashcode=md5,
        ),
    )
    check(doc.get("rfsId") and doc.get("docId"), "文件登记结果不完整")
    vacant(api, parent, name, 0)
    upload_core.guard_new_upload(api, parent, p)
    verify(api)
    result = api.post(
        BASE + "insert",
        dict(
            parentId=parent,
            projectId=pid,
            docType=0,
            docName=name,
            docId=doc["docId"],
            docDescript=entry["remark"],
            docSize=entry["size"],
            docPath=key,
            rfsId=doc["rfsId"],
            xbType=0,
        ),
        **header(api),
    )
    # get() can omit docSize; the directory row provides the committed size.
    target = upload_core.FileIdentity(pid, parent, int(result["id"]), doc["docId"],
                                      name, "V1", doc["rfsId"], entry["size"], int(api.h["orgId"]))
    r = api.file(parent, target.file_id)
    check(target.matches(r), "新文件未核实，请回读目标和版本，禁止自动重试")
    return r["id"]


WORKERS = 4


def run_files(files, execute):
    """The same manifest order is used for preview and receipts, even on partial failure."""
    def one(entry):
        try:
            result=execute(entry)
            return dict(path=entry["path"], **pick(entry,"remark","crc64"), **result)
        except UploadBlocked as exc:
            return dict(path=entry["path"],**exc.details)
        except Exception as exc:
            return dict(path=entry["path"], status="unverified", message=safe_error(exc))

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        items = list(pool.map(one, files))
    done = [x for x in items if x["status"] == "verified"]
    return dict(status="verified" if len(done) == len(items) else "unverified",
                verified_count=len(done), total=len(items), results=items,
                message="全部核验通过" if len(done)==len(items) else "部分操作未核实，请逐项回读，禁止整批重试。")


def import_tree(api, parent, local, entries):
    directory = Path(local).parent
    mapping = {"": parent}
    created = []
    files = []
    for e in entries:
        key = e["path"]
        if not e["folder"]:
            files.append(e)
            continue
        try:
            verify(api)
            where = mapping[key.rpartition("/")[0]]
            mapping[key] = create_dir(api, where, (directory / key).name)
            created.append(dict(path=key, id=mapping[key]))
        except Exception as exc:
            return dict(status="unverified", created=created, uncertain_path=key,
                        skipped=[x["path"] for x in entries if not x["folder"] or x["path"] not in mapping],
                        message="建目录中断，尚未传文件，请回读目录。" + safe_error(exc))

    def send(e):
        verify(api)
        key = e["path"]
        where = mapping[key.rpartition("/")[0]]
        return dict(id=first_file(api, where, directory / key, e), status="verified")

    result = run_files(files, send)
    created.extend(dict(path=r["path"], id=r["id"]) for r in result["results"] if r["status"]=="verified")
    return dict(result, created=created)


def _grouped_targets(specs, org, pid):
    """Group only version targets from this project. inspect_one reports malformed entries."""
    wanted = {}
    for spec in specs:
        if not isinstance(spec, dict) or not isinstance(spec.get("file_address"), str):
            continue
        try:
            owner, project_id, parent, fid, _, _ = control.parse_address(spec["file_address"])
        except ValueError:
            continue
        if (owner, project_id) == (org, pid):
            wanted.setdefault(parent, set()).add(fid)
    return wanted


def batch_plan(api, specs, root):
    from rdapi import upload
    check(isinstance(specs,list) and specs, "需要非空文件清单")
    org, pid = int(api.h["orgId"]), int(api.h["projectId"])
    seen, docs_seen = {}, {}
    targets = _grouped_targets(specs, org, pid)
    lookup = upload_core.PhaseLookups(api, targets)

    def batch_path(parent, *, new):
        # A new file and a version can share a folder or only a common
        # ancestor. Only the row is shared, not the destination checks.
        names, seen = [], set()
        while parent:
            check(parent not in seen, "目录循环")
            seen.add(parent)
            row = lookup.once(("folder", parent), lambda fid=parent: node(api, fid, True))
            if new and not names:
                check(not row.get("isLink") and not row.get("isTaskDir"), "不支持写入引用或任务目录")
            names.append(row["docName"])
            parent = int(row["parentId"])
        return names[::-1]

    def inspect(spec):
        check(isinstance(spec,dict) and isinstance(spec.get("local_file"),str)
              and set(spec)-{"remark"} in ({"local_file","target_folder"},{"local_file","file_address"}),
              "每项需要 local_file，另选 target_folder 或 file_address 之一")
        p = Path(spec["local_file"])
        check(p.is_file(), "批量清单只接受文件，整目录请用 upload")
        entry = manifest(spec["local_file"])[0]
        entry.update(local_file=str(p),can_upload=True,
                     remark=operation_log(spec.get("remark",""),new="file_address" not in spec))
        if "file_address" in spec:
            o, project_id, parent, fid, name, ver = control.parse_address(spec["file_address"])
            check((o,project_id)==(org,pid), "批量上传仅限同一项目")
            row = lookup.file(parent, fid)
            preview = upload(api,parent,fid,name,ver,str(p),False,remark=entry["remark"],
                             row=row,project_name=api.project_name)
            entry["base_ref"] = row.get("rfsId")
            entry.update(pick(preview,"expected_version","current_version","version_conflict","state"))
            row = preview["target"]
            entry.update(file_id=fid,document=row["docId"],from_version=ver,
                         to_version="V"+str(int(ver[1:])+1),name=name)
            folders = batch_path(parent, new=False)
        else:
            parent = spec["target_folder"]
            check(type(parent) is int and parent>=0,"新增文件需提供有效目标目录编号")
            name = p.name
            upload_core.guard_new_upload(api,parent,p)
            folders = batch_path(parent, new=True)
            if parent:
                permission(api,dict(id=parent),"file_upload")
            vacant(api,parent,name,0)
            entry.update(from_version="新增",to_version="V1",name=name)
        entry.update(parent=parent,path="/".join(root+folders+[name]))
        return entry

    def inspect_one(spec):
        try:
            return inspect(spec)
        except Exception as exc:
            failed=pick(spec,"local_file","file_address","target_folder") if isinstance(spec,dict) else {}
            if isinstance(exc,UploadBlocked):
                return dict(failed,**exc.details)
            return dict(failed,can_upload=False,reason="PREFLIGHT_FAILED",message=safe_error(exc))

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        entries=list(pool.map(inspect_one,specs))
    for item in entries:
        if not item["can_upload"]:
            continue
        keys=[(seen,(item["parent"],item["name"].casefold()))]
        if "document" in item:
            keys.append((docs_seen,item["document"]))
        for index,key in keys:
            if key in index:
                for duplicate in (item,index[key]):
                    duplicate.update(can_upload=False,reason="DUPLICATE_TARGET",message="清单目标重复")
            index[key]=item
    return entries


def submit_batch(api, entries):
    from rdapi import upload
    # Use fresh rows, never preflight rows. A longer queue must not retain a
    # snapshot while other files are being sent. Every final readback is live.
    targets = {}
    if len(entries) <= WORKERS:
        for e in entries:
            if "file_id" in e:
                targets.setdefault(e["parent"], set()).add(e["file_id"])
    lookup = upload_core.PhaseLookups(api, targets) if targets else None

    def send(e):
        verify(api)
        if "file_id" not in e:
            return dict(status="verified", id=first_file(api,e["parent"],Path(e["local_file"]),e),version="V1")
        r=upload(api,e["parent"],e["file_id"],e["name"],e["from_version"],e["local_file"],True,
                 approved_digest=e["digest"],expected_doc_id=e["document"],expected_generation=api.epoch,
                 row=lookup.file(e["parent"],e["file_id"]) if lookup else None,
                 project_name=api.project_name,
                 expected_ref=e.get("base_ref"),remark=e["remark"])
        return dict(status=r["status"], id=e["file_id"],crc64=r.get("crc64"),
                    version=e["to_version"] if r["status"]=="verified" else None,
                    message=r.get("message",""),**pick(r,"origin_warning"))
    return run_files(entries,send)


def safe_error(exc):
    return (
        str(exc)[:180]
        if isinstance(exc, (RuntimeError, ValueError))
        else type(exc).__name__
    )


def stamp(plan):
    return hashlib.sha256(
        json.dumps(plan, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()


def build(api, args):
    op = args["action"]
    fid, parent = args["entry_id"], args["target_folder"]
    name = args["value"]
    pid = int(api.h["projectId"])
    check((op in ACTIONS or op=="upload-many") and fid >= 0 and parent >= 0, "操作或编号不正确")
    check(
        op in ("upload", "mkdir", "mkdirs", "copy", "move") or not parent,
        "此操作不能指定目标目录",
    )
    check(
        op in ("upload", "mkdir", "mkdirs", "rename", "note", "remove-note", "revert")
        or op=="upload-many" or not name,
        "此操作不接收额外参数",
    )
    if op == "upload-many":
        # The two membership checks are independent. Both finish before
        # opening local files, resolving targets or starting any write.
        with ThreadPoolExecutor(max_workers=1) as pool:
            projects = pool.submit(api.projects)
            orgs = api.post(accounts.ORG_PATH)
            available = projects.result()
        verify(api)
    else:
        orgs = api.post(accounts.ORG_PATH)
        available = api.projects()
    org = next((x["orgName"] for x in orgs if str(x["id"]) == api.h["orgId"]), None)
    api.project_name = next((x["name"] for x in available if str(x["id"]) == str(pid)), None)
    check(org and api.project_name, "组织或项目不可见")
    root = [org, api.project_name]
    plan = dict(
        action=op,
        org=org,
        project=api.project_name,
        target_folder=parent,
        **docs.identity(api),
    )
    if op == "upload-many":
        check(not fid and not parent,"每个文件单独指定目标")
        entries=batch_plan(api,name,root)
        blocked=sum(not e["can_upload"] for e in entries)
        if blocked:
            return dict(plan,status="blocked",can_upload=False,blocked_count=blocked,total=len(entries),entries=entries)
        return dict(plan,entries=entries,bytes=sum(e["size"] for e in entries),total=len(entries))
    if op in ("upload", "mkdir", "mkdirs"):
        check(not fid, "新建时仅传目标目录")
        target = destination(api, parent)
        if parent:
            permission(
                api, dict(id=parent), "file_upload" if op == "upload" else "file_create"
            )
        if op == "mkdirs":
            names = json.loads(name)
            check(
                isinstance(names, list)
                and names
                and all(isinstance(n, str) for n in names)
                and len(set(n.casefold() for n in names)) == len(names),
                "需提供不重复的目录名 JSON 数组",
            )
            for n in names:
                vacant(api, parent, n, 1)
            return dict(
                plan,
                target="/".join(root + target),
                entries=[dict(path=n, folder=True) for n in names],
            )
        if op == "upload":
            log = operation_log(args["remark"],new=True)
            items = manifest(name)
            for item in items:
                if not item["folder"]:
                    upload_core.guard_new_upload(api,parent,Path(name).parent / item["path"])
                    item["remark"]=log
            plan.update(
                local_path=name,
                entries=items,
                bytes=sum(i.get("size", 0) for i in items),
                version="新增文件 → V1",
            )
            name = Path(name).name
        vacant(api, parent, name, int(op == "mkdir" or plan["entries"][0]["folder"]))
        return dict(plan, target="/".join(root + target + [name]))
    return inspect_change(api, args, plan, root)


def prepare(org, pid, action, entry_id=0, target_folder=0, value="", channel=CHANNEL, remark="", *, submit=False, reservation=None):
    nonce = reservation or reserve(channel)
    check(not submit or action in ("upload","upload-many"),"只有上传可直接提交")
    args = dict(
        action=action, entry_id=entry_id, target_folder=target_folder, value=value,remark=remark
    )
    with project(org, pid) as api:
        plan = build(api, args)
        if plan.get("status")=="blocked":
            for entry in plan["entries"]:
                entry.pop("digest",None)
                entry.pop("base_ref",None)
            return plan
        record = dict(
            nonce=nonce,
            org=org,
            pid=pid,
            actor=api.h["crmId"],
            epoch=api.epoch,
            args=args,
            digest=stamp(plan),
            issued=time.time(),
        )
        with review_lock(channel):
            verify(api)
            consume_reservation(channel, nonce, None if submit else record)
    if submit:
        return _execute(record)
    for e in plan.get("entries", []):
        e.pop("digest", None)
        e.pop("base_ref", None)
    if "history" in plan:
        plan["history"].pop("docRfs", None)
    return dict(
        plan,
        request_id=nonce,
        status="preview",
        question="确认执行以上操作吗？请在对话中另行回复。",
    )


def decide(request_id, decision, user_reply, channel=CHANNEL):
    check(
        request_id and decision in ("confirm", "cancel") and user_reply.strip(),
        "需要明确决定和回复原文",
    )
    with review_lock(channel):
        record = pending(channel)
        check(
            record.get("nonce") == request_id and "digest" in record,
            "预检已失效或不属于本端",
        )
        pending(channel, clear=True)
    if decision == "cancel":
        return dict(status="cancelled")
    check(
        not re.search(
            r"[?？]|取消|暂缓|暂停|稍后|先别|不同意|等一下|不要|不传|不行|别动|不用|不确认|不可以|先不|别传|别删|再说|是否|吗|\b(no|wait|cancel|stop)\b",
            user_reply,
            re.I,
        ),
        "回复有保留，请重新预检",
    )
    check(0 <= time.time() - record["issued"] <= 900, "预检已过期，请重新核对")
    args = record["args"]
    if args["action"] in ("upload-many","upload"):
        check(not re.search(r"只传|只上传|只要|除了|排除|跳过|换稿|先传|仅传|仅上传|不包括|等会|等等|\b(only|except|skip)\b",user_reply,re.I),
              "回复未明确同意整批，需按新范围重新预检")
    return _execute(record)


def _execute(record):
    args = record["args"]
    with project(record["org"], record["pid"]) as api:
        check(
            api.epoch == record["epoch"] and api.h["crmId"] == record["actor"],
            "账号已变化",
        )
        plan = build(api, args)
        if plan.get("status")=="blocked":
            for entry in plan["entries"]:
                entry.pop("digest",None)
                entry.pop("base_ref",None)
            return plan
        check(stamp(plan) == record["digest"], "内容、路径或云端状态已变化，请重新预检")
        verify(api)
        try:
            if args["action"] in ("upload", "mkdirs"):
                return import_tree(
                    api, args["target_folder"], args["value"], plan["entries"]
                )
            if args["action"] == "upload-many":
                return submit_batch(api,plan["entries"])
            if args["action"] == "mkdir":
                return dict(
                    status="verified",
                    id=create_dir(api, args["target_folder"], args["value"]),
                )
            return apply_change(api, args, plan)
        except Exception as exc:
            return dict(
                status="unverified",
                message="请回读核实，不自动重试。" + safe_error(exc),
            )


def find_record(api, kind, fid, key, value):
    page = 1
    seen = set()
    while page:
        data = docs.records_with(api, kind, fid, page, 100)
        for x in data["items"]:
            check(x.get("id") not in seen, "记录分页重复")
            seen.add(x["id"])
            if str(x.get(key)) == str(value):
                return x
        page = data["next_page"]
    return None


def history(api, r, label):
    target = int(label.upper().removeprefix("V"))
    check(0 < target < int(r["docVersionNumber"]), "只能还原较早版本")
    page = 1
    while True:
        data = api.post(
            BASE + "v355/getDocVersionList",
            pick(r, "docId", "docName", "parentId"),
            sourceName="项目文档",
            paperFlag=False,
            pageNo=page,
            pageSize=100,
        )
        for row in data["list"]:
            if row["docId"] == r["docId"] and int(row["docVersionNumber"]) == target:
                check(row.get("docRfs"), "历史文件标识缺失")
                return pick(row, "id", "docSize", "docVersionNumber", "docId", "docRfs")
        check(page < data["pages"], "没有找到历史版本")
        page += 1


def subtree(api, fid):
    """Bind directory changes to the visible descendants, including file versions."""
    queue = [(fid, "")]
    seen = {fid}
    result = []
    for parent, prefix in queue:
        for batch in pages(api, parent):
            verify(api)
            states = control.states(api, [x["id"] for x in batch if x["docType"] == 0])
            for child in batch:
                key = child["id"]
                check(
                    key not in seen
                    and child["parentId"] == parent
                    and str(child["projectId"]) == api.h["projectId"],
                    "子项重复或不属于本目录",
                )
                seen.add(key)
                check(
                    not child.get("isLink") and not child.get("isTaskDir"),
                    "子目录含引用或任务目录",
                )
                relative = prefix + child["docName"]
                if child["docType"] == 1:
                    queue.append((key, relative + "/"))
                else:
                    check(
                        child["docType"] == 0 and states[key]["state"] == "未锁定",
                        "子文件被占用或状态未知",
                    )
                result.append(
                    dict(
                        path=relative,
                        **pick(child, "id", "docType", "docId", "docVersionNumber"),
                    )
                )
    return sorted(result, key=lambda x: x["id"])


def inspect_change(api, args, plan, root):
    op, fid, parent, name = (
        args[k] for k in ("action", "entry_id", "target_folder", "value")
    )
    if op == "restore":
        row = find_record(api, "recycle", 0, "id", fid)
        check(row and row.get("fileId"), "未找到本项目回收记录")
        return dict(
            plan,
            record=row,
            target="/".join(root + [row["filePath"] or "", row["docName"]]),
        )
    r = node(api, fid)
    check(
        not r.get("isLink") and not r.get("isTaskDir"), "引用或任务目录请使用官方客户端"
    )
    folder = r["docType"] == 1
    parts = docs.breadcrumb(api, r["parentId"], {})
    plan.update(
        source="/".join(root + parts + [r["docName"]]),
        entry=pick(
            r,
            "id",
            "parentId",
            "docId",
            "docType",
            "docName",
            "docVersionNumber",
            "updateTime",
        ),
    )
    if op in ("rename", "copy", "move", "trash"):
        permission(
            api,
            r,
            {
                "rename": "file_rename",
                "copy": "file_copy",
                "move": "file_cut",
                "trash": "file_delete",
            }[op],
        )
        if folder:
            plan["descendants"] = subtree(api, fid)
            check(
                not plan["descendants"] or op in ("rename", "move"),
                "暂不支持复制或回收非空目录",
            )
            check(
                parent not in {x["id"] for x in plan["descendants"]},
                "不能移动到自身子目录",
            )
        elif op != "copy":
            check(control.live(api, r)["state"] == "未锁定", "文件占用或状态不明确")
        if op == "rename":
            check(
                name != r["docName"]
                and (
                    folder
                    or Path(name).suffix.lower() == Path(r["docName"]).suffix.lower()
                ),
                "请使用不同名称并保留扩展名",
            )
            vacant(api, r["parentId"], name, int(folder))
            plan["target"] = "/".join(root + parts + [name])
        elif op in ("copy", "move"):
            check(parent != fid and parent != r["parentId"], "请指定不同的目标目录")
            target = destination(api, parent)
            if parent:
                permission(api, dict(id=parent), "file_paste")
            vacant(api, parent, r["docName"], int(folder))
            plan.update(target="/".join(root + target + [r["docName"]]))
        else:
            plan["target"] = "项目回收站"
    elif op in ("favorite", "unfavorite"):
        prior = find_record(api, "favorites", 0, "fileId", fid)
        check(
            bool(prior) == (op == "unfavorite"), "收藏状态已变化，或该操作无需重复执行"
        )
        plan["record"] = prior
    else:
        check(not folder, "此操作仅支持文件")
        if op in ("watch", "unwatch"):
            check(
                docs.flags(api, fid).get("reminder") is (op == "unwatch"),
                "提醒状态不符",
            )
            if op == "unwatch":
                check(receipt(api, fid), "只允许关闭本机经核验设置过的提醒")
            plan["target"] = (
                "提醒本人"
                if op == "watch"
                else "关闭此文件的原生提醒（可能影响其他接收人）"
            )
        elif op == "revert":
            permission(api, r, "file_upload")
            control.writable(api, r)
            plan.update(
                history=history(api, r, name),
                current=version(r),
                restore_from=name,
                target="将指定历史版还原为当前内容，版本以回读为准",
            )
        elif op == "note":
            check(
                0 < len(name.strip()) <= 300 and not re.search("[<>@]", name),
                "请提交 1–300 字纯文本，不支持提及他人",
            )
            plan.update(note=name, previous=docs.flags(api, fid).get("docNoteSum") or 0)
        elif op == "remove-note":
            row = find_record(api, "notes", fid, "id", name)
            check(
                row and str(row.get("createBy")) == api.h["userId"],
                "只能删除本人的备注",
            )
            plan["record"] = row
    return plan


def apply_change(api, args, plan):
    op, fid, parent, value = (
        args[k] for k in ("action", "entry_id", "target_folder", "value")
    )
    pid, org, uid = plan["project_id"], plan["org_id"], int(api.h["userId"])
    hdr = header(api)
    if op == "restore":
        row = plan["record"]
        api.post(
            BASE + "recycled/restoreProjectFile",
            dict(restoreIds=[fid], projectId=pid),
            sourceName="项目文档-回收站",
            projectName=api.project_name,
        )
        item = node(api, row["fileId"])
        check(
            item["docName"] == row["docName"]
            and find_record(api, "recycle", 0, "id", fid) is None,
            "恢复未核实",
        )
        return dict(status="verified", entry=docs.item(api, item, {}))
    r = plan["entry"]
    ids = [pick(r, "id", "docId")]
    if op == "rename":
        api.post(
            BASE + "reName",
            dict(
                id=fid,
                docId=r.get("docId"),
                originaName=r["docName"],
                docName=value,
                docSource=0,
            ),
            **hdr,
        )
        updated = node(api, fid)
        check(
            updated["docName"] == value and updated["parentId"] == r["parentId"],
            "改名未核实",
        )
        if r["docType"] == 1:
            check(subtree(api, fid) == plan["descendants"], "目录子项有变化，请复核")
    elif op in ("move", "copy"):
        files, dirs = ([fid], []) if not r["docType"] else ([], [fid])
        if op == "move":
            api.post(
                BASE + "cutPaperDocs",
                dict(
                    ids=str(fid),
                    projId=pid,
                    sourceProjId=pid,
                    parentId=parent,
                    sourceParentId=r["parentId"],
                    doc=str(fid) if files else "",
                    dir=str(fid) if dirs else "",
                    dirIdSet=dirs,
                    docIdSet=files,
                    idSet=[fid],
                ),
                **hdr,
            )
            check(node(api, fid)["parentId"] == parent, "移动未核实")
            if dirs:
                check(
                    subtree(api, fid) == plan["descendants"], "目录子项有变化，请复核"
                )
        else:
            api.post(
                "/doc/paste/crossOrgPaste",
                dict(
                    crmId=int(api.h["crmId"]),
                    targetOrgId=org,
                    targetProjectId=pid,
                    targetDirId=parent,
                    sourceOrgId=org,
                    sourceProjectId=pid,
                    docs=files,
                    dirs=dirs,
                    sourceDocSource=0,
                    targetDocSource=0,
                    pasteType=0,
                ),
            )
            copies = [
                x
                for batch in pages(api, parent)
                for x in batch
                if x["docName"] == r["docName"]
                and x["docType"] == r["docType"]
                and x["id"] != fid
            ]
            check(len(copies) == 1, "复制尚未核实，稍后查看目标目录")
            return dict(status="verified", id=copies[0]["id"])
    elif op == "trash":
        api.post(BASE + "v340/deleteProjectDoc", dict(docIds=str(fid)), **hdr)
        row = find_record(api, "recycle", 0, "fileId", fid)
        check(row and row["docName"] == r["docName"], "回收结果未核实")
        return dict(status="verified", record=row)
    elif op == "revert":
        h = plan["history"]
        api.post(
            BASE + "v355/reBackDocVersion",
            dict(
                docId=h["docId"],
                id=h["id"],
                updateBy=uid,
                docSize=h["docSize"],
                fileId=fid,
            ),
            **hdr,
        )
        current = api.file(r["parentId"], fid)
        check(
            current["docId"] == r["docId"]
            and version(current) != plan["current"]
            and str(current.get("rfsId")) == str(h["docRfs"])
            and int(current["docSize"]) == int(h["docSize"]),
            "还原后版本未核实",
        )
        return dict(status="verified", current=version(current), restore_from=value)
    elif op in ("watch", "unwatch"):
        enable = op == "watch"
        if enable:
            api.post(
                BASE + "reminder",
                dict(
                    docSource=0,
                    acceptIds=[uid],
                    acceptMemberIds=[],
                    fileIds=ids,
                    projectId=pid,
                ),
                paperFlag=False,
                **hdr,
            )
        else:
            api.post(BASE + "closeReminder", dict(docSource=0, fileIds=ids))
        check(docs.flags(api, fid).get("reminder") is enable, "提醒状态未核实")
        receipt(api, fid, "add" if enable else "remove")
    elif op in ("favorite", "unfavorite"):
        add = op == "favorite"
        if add:
            api.post(
                "/global/favorite/add",
                dict(
                    crmId=int(api.h["crmId"]),
                    docId=r.get("docId"),
                    docType=r["docType"],
                    docSource=0,
                    fileId=fid,
                    userId=uid,
                    projectId=pid,
                    orgId=org,
                ),
            )
        else:
            api.post(
                "/global/favorite/batchDel",
                dict(crmId=int(api.h["crmId"]), favoriteIdList=[plan["record"]["id"]]),
            )
        check(
            bool(find_record(api, "favorites", 0, "fileId", fid)) == add,
            "收藏状态未核实",
        )
    elif op == "note":
        api.post(
            BASE + "addFileNoteInfo",
            dict(
                sourceFlag=0,
                content=value,
                extContent=value,
                docId=r["docId"],
                fileId=fid,
                flag=False,
                crmIds=[],
                msg=value,
                source=0,
            ),
            **hdr,
        )
        check(
            docs.flags(api, fid)["docNoteSum"] == plan["previous"] + 1
            and find_record(api, "notes", fid, "content", value),
            "新增备注未核实",
        )
    elif op == "remove-note":
        api.post(
            BASE + "delFileRemark",
            dict(id=plan["record"]["id"], docId=r["docId"]),
            **hdr,
        )
        check(find_record(api, "notes", fid, "id", value) is None, "备注删除未核实")
    else:
        raise ValueError("不支持的操作")
    return dict(status="verified", action=op, id=fid)
