"""Per-user, cross-process native editing. No credentials or document bytes in receipts."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
import hashlib
import json
import os
import re
import secrets
from functools import partial
import upload_core
import threading

import auth
import control
import documents
import platform_store as store
import rdapi
from folder_download import component
from rdapi import check, permission, version, operation_log

BASE = "/doc/project/"
DONE = {"handed_off", "verified", "unchanged", "aborted", "not_started"}
SAVE = threading.Lock()
WORKERS = 4


def root():
    return store.state_dir() / "edits"


@contextmanager
def exclusive(path):
    """OS releases this guard on crash. Never leave a database transaction across HTTP."""
    with path.open("a+b") as f:
        if store.WINDOWS:
            import msvcrt
            f.seek(0)
            try:
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                raise ValueError("另一个编辑操作正在执行，请稍后查看状态") from None
        else:
            import fcntl
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError("另一个编辑操作正在执行，请稍后查看状态") from None
        yield


def save(s, item=None, **changes):
    with SAVE:
        if item is not None:
            item.update(changes)
        folder = root() / s["session_id"]
        tmp = folder / "state.tmp"
        with tmp.open("w", encoding="utf8") as f:
            json.dump(s, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, folder / "state.json")


def load(sid):
    check(re.fullmatch(r"edit_[0-9a-f]{24}", sid), "编辑会话编号无效")
    path = root() / sid / "state.json"
    check(path.is_file(), "找不到本机编辑会话")
    s = json.loads(path.read_text("utf8"))
    check(s["session_id"] == sid, "编辑记录不一致")
    return s


def report(s, status):
    keys = ("id","parent","name","version","status","local_path","new_version","remark","crc64","message",
            "cloud_version","cloud_state","matches_upload","lock_time","origin_warning")
    return dict(view="edit", draft_only=s.get("draft_only",False), queue_job=s.get("queue_job",""), logged_in=True, session_id=s["session_id"], status=status, project=s["project"],
                org_id=s["org"], project_id=s["pid"],
                items=[rdapi.pick(x,*keys) for x in s["items"]])


def actor(s, a):
    documents.verify(a)
    check(s["epoch"] == a.epoch and s["account"] == a.h["crmId"] and
          s["user"] == a.h["userId"], "账号或登录会话变化，停止操作，请人工核对锁")


def same_lock(s,x,st):
    return (st["state"] == "本地编辑" and st.get("lockType") == 0 and
            str(st.get("lockUserId")) == s["user"] and bool(x.get("lock_time")) and
            st.get("lockTime") == x["lock_time"])


def base_identity(s, x):
    return upload_core.FileIdentity(s["pid"],x["parent"],x["id"],x["doc"],x["name"],
                                    x["version"],x["rfs"],org=s["org"])


def evidence(s, x, a, *, locked=True, lookup=None):
    actor(s,a)
    r = (lookup or a).file(x["parent"], x["id"])
    check(version(r) == x["version"] and r.get("rfsId") == x["rfs"],
          f"VERSION_CONFLICT 基准 {x['version']}，云端 {version(r)}，保留本地稿")
    check(base_identity(s,x).matches(r), "文件身份或路径已变化")
    st = control.live(a,r)
    if locked:
        check(same_lock(s,x,st), "LOCK_CHANGED 蓝锁已丢失或已更换")
    actor(s,a)
    return r,st


def manual_open(name):
    # Best effort only. Another PC and saved-but-not-yet-uploaded copies are not visible.
    if not store.WINDOWS:
        return False
    import win32gui
    hits = []
    def inspect(hwnd, _):
        title = win32gui.GetWindowText(hwnd)
        if "智慧云编辑" in title and name.casefold() in title.casefold():
            hits.append(True)
        return True
    win32gui.EnumWindows(inspect, None)
    return bool(hits)


def guard(s,x,a,writing=True,*,checks=None,lookup=None):
    if writing:
        # Both are read-only. Join before taking fresh version and lock evidence.
        allowed = checks.submit(permission,a,dict(id=x["id"]),"file_upload")
        try:
            a.post(BASE+"docStatus",dict(ids=[x["id"]],doType=2))
        finally:
            allowed.result()
    row,st = evidence(s,x,a,lookup=lookup)
    if writing:
        check(st.get("auditStatus") not in (None,0,1,6,8), "审核状态不允许更新")
    check(not manual_open(x["name"]), "检测到同名智慧云编辑窗口，请先核对人工稿")
    return row


def headers(s):
    return dict(sourceName="项目文档",projectName=s["project"],paperFlag=False)


@contextmanager
def operation(org,pid):
    # HTTPX shares a pool within one account and one operation only. No credentials
    # or clients survive the call. Auxiliary reads must not wait on the worker pool.
    with documents.project(org,pid) as api, ThreadPoolExecutor(WORKERS) as workers, ThreadPoolExecutor(WORKERS) as checks:
        yield api, partial(parallel,api=api,workers=workers), checks


def lookups(api,items):
    # Do not share an early response with later waves waiting for a worker.
    if len(items)>WORKERS:
        return None
    targets={}
    for item in items:
        targets.setdefault(item["parent"],set()).add(item["id"])
    return upload_core.PhaseLookups(api,targets)


def parallel(s, items, fn, *, api, workers):
    def worker(x):
        try:
            actor(s,api)
            fn(s,x,api)
            actor(s,api)
            return True
        except Exception as exc:
            msg = str(exc)[:180] if isinstance(exc,(ValueError,RuntimeError)) else type(exc).__name__
            phase = x["status"]
            if phase not in DONE:
                if phase in ("acquiring","releasing","submitting"):
                    phase = "unverified"
                elif "VERSION_CONFLICT" in msg or "LOCK_CHANGED" in msg or "文件身份" in msg:
                    phase = "conflict"
                save(s,x,status=phase,message=msg)
            return False
    # Drain every worker before deciding whether to roll back or advance.
    return all(list(workers.map(worker,items)))


def preflight(s,x,a,*,checks,lookup):
    r = (lookup or a).file(x["parent"],x["id"])
    check(r["docName"] == x["name"] and not r.get("isLink") and r.get("docType",0)==0,
          "文件改名或不是可编辑原件")
    check(version(r)==x["version"], f"VERSION_CONFLICT 基准 {x['version']}，云端 {version(r)}")
    check(x.get("expected_doc",r["docId"])==r["docId"],"排队文件身份已变化")
    check(r.get("rfsId") and r.get("docId"), "缺少文档或存储编号")
    check(base_identity(s,dict(x,doc=r["docId"],rfs=r["rfsId"])).matches(r), "文件身份或路径已变化")
    # A partial batch status is not proof that a file is free. Re-query such
    # rows individually and always obtain fresh individual evidence at acquire.
    checked = None
    if lookup is not None and len(s["items"]) > 1:
        states = lookup.once("states",lambda: control.states(a,[item["id"] for item in s["items"]]))
        if "lockState" in states[x["id"]]:
            checked = states[x["id"]]
    control.writable(a,r,checked)
    check(not manual_open(x["name"]), "已有人工编辑窗口")
    allowed = checks.submit(permission,a,r,"file_upload")
    try:
        permission(a,r,"file_download")
    finally:
        allowed.result()
    save(s,x,doc=r["docId"],rfs=r["rfsId"],status="checked")


def acquire(s,x,a):
    r,st = evidence(s,x,a,locked=False)
    control.writable(a,r,st)
    check(not manual_open(x["name"]), "已有人工编辑窗口")
    save(s,x,status="acquiring")
    actor(s,a)
    ok = a.post(BASE+"setDocLock",dict(docId=str(x["doc"]),projid=str(s["pid"]),
                                     logType=1,lockType="0",id=None),**headers(s))
    check(ok is True,"未确认取得蓝锁，需核查")
    r,st = evidence(s,x,a,locked=False)
    check(st["state"]=="本地编辑" and str(st.get("lockUserId"))==s["user"] and
          st.get("lockTime"), "无法确认本次蓝锁，请核查")
    save(s,x,status="locked",lock_time=st["lockTime"])
    folder = root()/s["session_id"]/str(x["id"])
    p = Path(a.download(r,folder)["file"])
    with p.open("rb") as f:
        digest=hashlib.file_digest(f,"sha256").hexdigest()
    evidence(s,x,a)
    save(s,x,status="ready",local_path=str(p),original=digest)


def release(s,x,a,final):
    guard(s,x,a,False)
    save(s,x,status="releasing")
    actor(s,a)
    check(a.post(BASE+"setDocUnLock",dict(docId=x["doc"],logType=6),**headers(s)) is not False, "解锁未成功")
    _,st=evidence(s,x,a,locked=False)
    check(st["state"]=="未锁定","解锁后出现新的占用，请核查")
    save(s,x,status=final,cloud_state=st["state"])


def cancel(s,x,a):
    release(s,x,a,"aborted")


def begin(files, *, queue_job="", expected=None, sid=None, epoch=None, active=None):
    check(isinstance(files,list) and files,"请提供一个或多个带版本的文件地址")
    parsed=[control.parse_address(url) for url in files]
    org,pid=parsed[0][:2]
    check(all(p[:2]==(org,pid) for p in parsed),"不同项目请分批编辑")
    check(len({p[3] for p in parsed})==len(parsed),"文件重复")
    items=[dict(id=i,parent=parent,name=component(name),version=v,status="checking")
           for _,_,parent,i,name,v in parsed]
    if expected:
        for x,f in zip(items,expected,strict=True):
            x["expected_doc"]=f["doc"]
    with operation(org,pid) as (a,run,checks):
        check(epoch is None or a.epoch==epoch, "登录变化，请重新排队")
        project=next((p["name"] for p in a.projects() if str(p["id"])==str(pid)),None)
        check(project,"项目不可见")
        sid=sid or "edit_"+secrets.token_hex(12)
        s=dict(session_id=sid,queue_job=queue_job,org=org,pid=pid,account=a.h["crmId"],user=a.h["userId"],
               epoch=a.epoch,project=project,items=items)
        folder=root()/sid
        folder.mkdir(parents=True,mode=0o700)
        with exclusive(folder/"busy"), exclusive(root()/"begin.lock"):
            save(s)
            if not run(s,items,partial(preflight,checks=checks,lookup=lookups(a,items))) or len({x.get("doc") for x in items})!=len(items):
                for x in items:
                    x.update(status="not_started",message=x.get("message") or "整批预检未通过或文档重复")
                save(s)
                return report(s,"blocked")
            if active and not active():
                for x in items:
                    x.update(status="not_started")
                save(s)
                return report(s,"stopped")
            if not run(s,items,acquire):
                run(s,[x for x in items if x["status"] in ("locked","ready")],cancel)
                return report(s,"attention")
            return report(s,"ready")


def local(s,x):
    folder=root()/s["session_id"]/str(x["id"])
    p=folder/component(x["name"])
    check(p==Path(x["local_path"]) and p.is_file() and p.resolve()==p and p.stat().st_size,
          "本地稿缺失、为空或路径已变")
    check(not any(folder.glob("~$*")), "本地 Office 文件可能仍在编辑，请关闭后再提交")
    return p


def inspect_draft(s,x,a,*,checks,lookup,origins=None):
    row=guard(s,x,a,checks=checks,lookup=lookup)
    path=local(s,x)
    with path.open("rb") as f:
        digest=hashlib.file_digest(f,"sha256").hexdigest()
    if origins is not None and digest!=x["original"]:
        origins[x["id"]]=upload_core.guard_upload(a,row,path)
    save(s,x,digest=digest,changed=digest!=x["original"],message="")


def stage(s,x,a,*,origins,checks):
    if not x["changed"]:
        return
    r=guard(s,x,a,checks=checks)
    p=local(s,x)
    origin=origins.get(x["id"])
    if origin is not None:
        origin.recheck(a,r,p)
    save(s,x,status="staging")
    with upload_core.snapshot(p,x["digest"]) as (buf,size,md5):
        key,crc=rdapi.stage(a,p,buf)
    evidence(s,x,a)
    uid=int(s["user"])
    common=dict(docName=x["name"],docSize=size,projId=s["pid"],updateBy=uid,docPath=key,
                xbType=r.get("xbType") or 0,docDescript=x["remark"])
    info=a.post("/doc/insert",dict(**common,parentId=x["parent"],docSource=0,createBy=uid,
                                  validateName=False,docHashcode=md5))
    check(info.get("rfsId"),"未取得文件存储编号")
    save(s,x,status="staged",crc64=crc,target=info["rfsId"],size=size,
         payload=dict(**common,id=x["id"],docId=x["doc"],docRfs=info["rfsId"]))


def last_check(s,x,a,*,origins,checks,lookup=None):
    path=local(s,x)
    with path.open("rb") as f:
        check(hashlib.file_digest(f,"sha256").hexdigest()==x["digest"],"暂存后本地内容已变")
    row=guard(s,x,a,checks=checks,lookup=lookup)
    origin=origins.get(x["id"])
    if origin is not None:
        origin.recheck(a,row,path)
    return origin


def matches(s,x,r):
    return bool(x.get("target") and base_identity(s,x).next_version(x["target"],x["size"]).matches(r))


def publish(s,x,a,*,origins,checks):
    origin=last_check(s,x,a,origins=origins,checks=checks)
    if not x["changed"]:
        return release(s,x,a,"unchanged")
    if origin is not None:
        origin.submitting(x["target"],x["size"],x["digest"])
    # Durable intent before release. No I/O or model turn between the two writes.
    save(s,x,status="submitting")
    actor(s,a)
    check(a.post(BASE+"setDocUnLock",dict(docId=x["doc"],logType=6),**headers(s)) is not False, "解锁未成功")
    check(a.post(BASE+"addDocVersion",x["payload"],sourceName="项目文档",projectName=s["project"]) is not False, "未确认新版，禁止自动重传")
    current=a.file(x["parent"],x["id"])
    check(matches(s,x,current),"未核实新版，禁止自动重传")
    warning=origin.published(current,x["digest"]) if origin is not None else {}
    st=control.live(a,current)
    save(s,x,status="verified",new_version=version(current),cloud_state=st["state"],**warning,
         message="" if st["state"]=="未锁定" else "新版已核实，当前有占用或状态未知，不再解锁")


def finish(session_id, *, abort=False, remark="", remarks=None, queue_job=""):
    s=load(session_id)
    with exclusive(root()/session_id/"busy"):
        s=load(session_id)
        check(s.get("queue_job","")==queue_job or (abort and not queue_job and queue_recoverable(s)),
              "排队保留中，用 claim_edit_job 接手或 cancel_edit_job 取消")
        items=s["items"]
        if abort:
            eligible=[x for x in items if x["status"] in ("locked","ready","staging","staged")]
            check(eligible,"无可自动释放的会话项，请查 edit_status，勿重复操作")
            with operation(s["org"],s["pid"]) as (_,run,_):
                run(s,eligible,cancel)
            return report(s,"aborted" if all(x["status"] in DONE for x in items) else "attention")
        check(not s.get("draft_only"),"本会话只改不传，请保留本地稿并用 abort_edit 释放锁")
        check(all(x["status"]=="ready" for x in items),"不是待编辑会话，先查 edit_status，不重复提交")
        remarks={} if remarks is None else remarks
        check(isinstance(remarks,dict) and set(remarks)<={str(x["id"]) for x in items},
              "逐项说明请用文件行 ID 字符串作为键")
        for x in items:
            x["remark"]=operation_log(remarks.get(str(x["id"]),remark))
        with operation(s["org"],s["pid"]) as (a,run,checks):
            # Keep checks at both boundaries. Only the read-only whole-batch checks
            # coalesce directory pages. Stage, publish and readback use fresh rows.
            origins={}
            def step(fn,**kw):
                return run(s,items,partial(fn,origins=origins,checks=checks,**kw))
            if not step(inspect_draft,lookup=lookups(a,items)):
                return report(s,"blocked")
            if not step(stage) or not step(last_check,lookup=lookups(a,items)):
                return report(s,"attention")
            ok=step(publish)
            return report(s,("completed" if ok else "attention"))


def status(session_id=""):
    if not session_id:
        active=[]
        account=str(auth.load()["crmId"])
        for path in root().glob("edit_*/state.json"):
            s=load(path.parent.name)
            if s["account"]!=account:
                continue
            count=sum(x["status"] not in DONE for x in s["items"])
            if count:
                active.append(dict(session_id=s["session_id"],project=s["project"],queue_job=s.get("queue_job",""),pending=count))
        return dict(status="local",sessions=active)
    s=load(session_id)
    with documents.project(s["org"],s["pid"]) as a:
        check(s["account"]==a.h["crmId"] and s["user"]==a.h["userId"],"账号不匹配")
        for x in s["items"]:
            try:
                r=a.file(x["parent"],x["id"])
                st=control.live(a,r)
                x.update(cloud_version=version(r),cloud_state=st["state"],matches_upload=matches(s,x,r))
                if s["epoch"]!=a.epoch:
                    x["message"]="登录会话已变化，仅供核对"
                elif x["status"] not in DONE:
                    if x["matches_upload"]:
                        x["message"]="当前版本匹配本次预传，禁止重复提交"
                    elif version(r)!=x["version"] or r.get("rfsId")!=x.get("rfs"):
                        x["message"]="云端版本已变化，请保留本地稿，不要重传或解锁"
                    elif not same_lock(s,x,st):
                        x["message"]="无法确认原蓝锁，请核对客户端，不要提交或解锁"
            except Exception as e:
                x.update(cloud_state="无法核实",message=type(e).__name__)
    return report(s,"inspected")


def queue_recoverable(s):
    import edit_queue
    return edit_queue.jobs(s["queue_job"])["status"]=="attention"


def handoff(sid, job, manual, draft_only=False):
    load(sid)
    with exclusive(root()/sid/"busy"):
        s=load(sid)
        check(s.get("queue_job")==job and all(x["status"]=="ready" for x in s["items"]),
              "会话已变化，请核对状态")
        with operation(s["org"],s["pid"]) as (a,run,checks):
            fn=partial(inspect_draft,checks=checks,lookup=lookups(a,s["items"]))
            check(run(s,s["items"],fn),"接手时版本或锁已变化，请核对会话")
        check(not any(x["changed"] for x in s["items"]),"副本已修改，请人工核对")
        s["queue_job"]=""
        s["draft_only"]=draft_only
        if manual:
            for x in s["items"]:
                x.update(status="handed_off",message="请本人在荣大客户端本地编辑并负责解锁")
                x.pop("local_path",None)
        save(s)
        return report(s,"handed_off" if manual else "ready")
