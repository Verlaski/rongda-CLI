"""Recoverable per-file download jobs. No credentials or signed URLs in job records."""

import hashlib
import secrets
import sqlite3
import stat
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing, contextmanager
from pathlib import Path

import auth
import platform_store as store
from documents import project, verify
from folder_download import component, pages
from locator import batch_targets, matches_target, read_file
from rdapi import check


def owner(*, download=False, api=None):
    session = auth.load()
    if api is not None:
        verify(api)
        check(
            str(session["crmId"]) == api.h["crmId"] and session.get("token") == api.h.get("token"),
            "登录已变化",
        )
    # Keep normal task identities stable. Environment logins can rotate their
    # token without rotating the generation, and may even share the default ID 0.
    scope = store.TARGET + "|" + str(session["crmId"]) + "|" + auth.generation()
    if download and auth.external_login():
        scope += "|" + session["token"]
    return hashlib.sha256(scope.encode()).hexdigest()


@contextmanager
def database():
    home = store.state_dir()
    home.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(home / "downloads.sqlite3", isolation_level=None)) as db:
        db.row_factory = sqlite3.Row
        db.executescript("""
        CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, owner TEXT, dest TEXT, state TEXT, worker TEXT, created REAL);
        CREATE TABLE IF NOT EXISTS items (job TEXT, seq INTEGER, address TEXT, state TEXT, file TEXT,
            bytes INTEGER, error TEXT, PRIMARY KEY(job,seq));
        CREATE INDEX IF NOT EXISTS download_state ON items(job,state,seq);
        """)
        yield db


def start(addresses, destination="", background=False):
    batch_targets(addresses)
    uid = owner(download=True)
    job = secrets.token_hex(12)
    base = Path(destination) if destination else store.downloads()
    check(base.is_absolute(), "请指定本机绝对目录")
    path = base / ("批量下载-" + job)
    path.mkdir(parents=True)
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "INSERT INTO jobs VALUES (?,?,?,?,?,?)",
            (job, uid, str(path), "queued", "", time.time()),
        )
        db.executemany(
            "INSERT INTO items VALUES (?,?,?,'pending',NULL,0,NULL)",
            ((job, i, url) for i, url in enumerate(addresses, 1)),
        )
        db.commit()
    launch(job, background)
    return manage("show", job)


def launch(job, background=True):
    if not background:
        return work(job)
    opts = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if store.WINDOWS:
        opts["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        opts["start_new_session"] = True
    subprocess.Popen([sys.executable, "-B", "-X", "utf8", str(Path(__file__).resolve()), job], **opts)


def lookup(db, job, uid):
    row = db.execute("SELECT * FROM jobs WHERE id=? AND owner=?", (job, uid)).fetchone()
    check(row, "当前登录会话无此下载任务")
    return row


PARALLEL = 3


@contextmanager
def _worker_guard(job):
    """Share the existing OS lock primitive. A crash releases the guard."""
    from edits import exclusive

    path = store.state_dir() / "download-workers"
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    with ExitStack() as stack:
        try:
            stack.enter_context(exclusive(path / (job + ".lock")))
        except ValueError:
            raise ValueError("下载进程仍在运行，请等本批传输结束后再续跑") from None
        yield


def _active(api, uid):
    check(owner(download=True, api=api) == uid, "登录已变化")


def _interrupted(task):
    if not task["worker"].startswith("batch-"):
        return False
    try:
        with _worker_guard(task["id"]):
            return True
    except ValueError:
        return False


def _heads(api, uid, targets, *, before):
    """One fresh scan per shared parent, stopping once all requested IDs appear."""
    groups = {}
    for seq, (_, _, parent, fid, _, _) in targets.items():
        groups.setdefault(parent, {})[fid] = seq
    result = {}
    for parent, ids in groups.items():
        try:
            _active(api, uid)
            if len(ids) == 1:
                fid, seq = next(iter(ids.items()))
                result[seq] = read_file(api, parent, fid, for_download=before)
            else:
                for batch in pages(api, parent):
                    for row in batch:
                        seq = ids.get(int(row["id"]))
                        if seq is not None:
                            result[seq] = row
                    if all(seq in result for seq in ids.values()):
                        break
                    _active(api, uid)
                for seq in ids.values():
                    result.setdefault(seq, ValueError("该目录下未找到文件，请重新查询列表"))
        except Exception as exc:
            for seq in ids.values():
                result[seq] = exc
    return result


def _match(api, row, target):
    if isinstance(row, Exception):
        raise row
    check(matches_target(api, row, target), "文件版本或位置已变化")
    check(row.get("hasDownBtn") in (None, "", True, 1, "1"), "无下载权限")


def _redirected(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _download(api, uid, directory, item, target, row):
    _match(api, row, target)
    name = component(target[4])
    dest = directory / str(item["seq"])
    check(
        directory.is_absolute() and not _redirected(directory) and not _redirected(dest), "本地路径异常"
    )
    if item["error"] and (dest / name).exists():
        # A crash or failed post-transfer verification may leave a local copy.
        # Retrying never replaces it, even if someone edited that file.
        dest = dest / ("重试-" + secrets.token_hex(8))
        dest.mkdir()
    check(not (dest / name).exists() and not (dest / name).is_symlink(), "不能覆盖本地文件")
    _active(api, uid)
    return api.download(row, str(dest))


def _failure(exc, output=None):
    reason = str(exc) if isinstance(exc, (RuntimeError, ValueError)) else type(exc).__name__
    if output:
        return (
            "failed",
            output["file"],
            output["bytes"],
            "下载后未能核实，请检查本机文件：" + reason[:120],
        )
    return "failed", None, 0, reason[:150]


def _transfer(api, uid, directory, batch, targets, before, pool):
    futures = {
        item["seq"]: pool.submit(
            _download, api, uid, directory, item, targets[item["seq"]], before[item["seq"]]
        )
        for item in batch
    }
    results, downloaded = {}, {}
    for seq, future in futures.items():
        try:
            downloaded[seq] = future.result()
        except Exception as exc:
            results[seq] = _failure(exc)
    after = _heads(api, uid, {i: targets[i] for i in downloaded}, before=False)
    for seq, output in downloaded.items():
        try:
            _active(api, uid)
            _match(api, after[seq], targets[seq])
            check(after[seq]["docId"] == before[seq]["docId"], "下载期间文件实体变化")
            for field in ("rfsId", "docSize"):
                left, right = before[seq].get(field), after[seq].get(field)
                if left not in (None, "") and right not in (None, ""):
                    check(str(left) == str(right), "下载期间文件内容信息变化")
            results[seq] = "complete", output["file"], output["bytes"], None
        except Exception as exc:
            results[seq] = _failure(exc, output)
    return results


def work(job):
    uid = owner(download=True)
    worker = "batch-" + secrets.token_hex(12)
    with database() as db, ExitStack() as clients, ThreadPoolExecutor(PARALLEL) as pool:
        task = lookup(db, job, uid)
        if task["state"] != "queued":
            return
        clients.enter_context(_worker_guard(job))
        if not db.execute(
            "UPDATE jobs SET state='running',worker=? WHERE id=? AND state='queued'",
            (worker, job),
        ).rowcount:
            return
        api = None
        while True:
            current = lookup(db, job, uid)
            if current["state"] != "running" or current["worker"] != worker:
                return
            batch = db.execute(
                "SELECT * FROM items WHERE job=? AND state='pending' ORDER BY seq LIMIT ?",
                (job, PARALLEL),
            ).fetchall()
            if not batch:
                break
            if owner(download=True) != uid:
                return
            results = {}
            try:
                parsed = batch_targets([item["address"] for item in batch])
                targets = {item["seq"]: target for item, target in zip(batch, parsed)}
                org, pid = next(iter(targets.values()))[:2]
                if api is None:
                    api = clients.enter_context(project(org, pid))
                check(
                    all(
                        t[:2] == (int(api.h["orgId"]), int(api.h["projectId"])) for t in targets.values()
                    ),
                    "下载项目异常",
                )
                before = _heads(api, uid, targets, before=True)
            except Exception as exc:
                results = {item["seq"]: _failure(exc) for item in batch}

            # Claim only the immediate wave, after lookup. No database lock is held
            # during an HTTP call. A pause during lookup prevents all its transfers.
            db.execute("BEGIN IMMEDIATE")
            current = lookup(db, job, uid)
            if current["state"] != "running" or current["worker"] != worker:
                db.rollback()
                return
            db.executemany(
                "UPDATE items SET state='running' WHERE job=? AND seq=? AND state='pending'",
                [(job, item["seq"]) for item in batch],
            )
            db.commit()
            if not results:
                results = _transfer(api, uid, Path(task["dest"]), batch, targets, before, pool)
            db.execute("BEGIN IMMEDIATE")
            db.executemany(
                "UPDATE items SET state=?,file=?,bytes=?,error=? WHERE job=? AND seq=? "
                "AND state='running' AND EXISTS(SELECT 1 FROM jobs WHERE id=? AND worker=?)",
                [(*values, job, seq, job, worker) for seq, values in results.items()],
            )
            db.commit()
        failed = db.execute(
            "SELECT 1 FROM items WHERE job=? AND state='failed' LIMIT 1", (job,)
        ).fetchone()
        db.execute(
            "UPDATE jobs SET state=? WHERE id=? AND worker=? AND state='running'",
            ("partial" if failed else "complete", job, worker),
        )


def manage(action, job="", page=1):
    uid = owner(download=True)
    check(page > 0, "页码从 1 开始")
    run = False
    with database() as db:
        if action == "list":
            result = db.execute(
                "SELECT id,state,created FROM jobs WHERE owner=? ORDER BY created DESC LIMIT 30 OFFSET ?",
                (uid, 30 * (page - 1)),
            )
            return dict(items=[dict(r) for r in result], page=page)
        db.execute("BEGIN IMMEDIATE")
        task = lookup(db, job, uid)
        state = task["state"]
        if action in ("pause", "cancel"):
            check(state in ("running", "queued", "paused"), "任务已结束")
            if action == "cancel" and _interrupted(task):
                db.execute(
                    "UPDATE items SET state='failed',error='下载进程中断，原文件未核实' "
                    "WHERE job=? AND state='running'",
                    (job,),
                )
            db.execute(
                "UPDATE jobs SET state=? WHERE id=?",
                ("paused" if action == "pause" else "cancelled", job),
            )
        elif action in ("resume", "retry"):
            check(
                state in ("paused", "partial", "queued")
                or (state == "running" and task["worker"].startswith("batch-")),
                "请先暂停任务，已取消的任务不可重启",
            )
            # A paused worker can still be finishing a transfer. Never return its
            # rows to the queue until the operating system releases its lock.
            with _worker_guard(job):
                db.execute(
                    "UPDATE items SET state='pending',error='上次进程中断，原文件未核实' "
                    "WHERE job=? AND state='running'",
                    (job,),
                )
                if action == "retry":
                    db.execute(
                        "UPDATE items SET state='pending' WHERE job=? AND state='failed'",
                        (job,),
                    )
                db.execute("UPDATE jobs SET state='queued',worker='' WHERE id=?", (job,))
            run = True
        else:
            check(action == "show", "不支持的任务操作")
        db.commit()
        if run:
            launch(job)
        # One snapshot for status, totals and both lists, even while a worker commits.
        db.execute("BEGIN")
        result = lookup(db, job, uid)
        counts = {
            x[0]: x[1]
            for x in db.execute("SELECT state,count(*) FROM items WHERE job=? GROUP BY state", (job,))
        }
        items = db.execute(
            "SELECT seq,address,state,file,bytes,error FROM items WHERE job=? ORDER BY seq LIMIT 30 OFFSET ?",
            (job, (page - 1) * 30),
        )
        failures = db.execute(
            "SELECT seq,address,file,error FROM items WHERE job=? AND state='failed' "
            "ORDER BY seq LIMIT 30 OFFSET ?",
            (job, (page - 1) * 30),
        )
        interrupted = (result["state"] == "running" or bool(counts.get("running"))) and _interrupted(
            result
        )
        check(owner(download=True) == uid, "登录已变化")
        return dict(
            job_id=job,
            status=result["state"],
            counts=counts,
            directory=result["dest"],
            page=page,
            items=[dict(r) for r in items],
            failures=[dict(r) for r in failures],
            next_failure_page=page + 1 if page * 30 < counts.get("failed", 0) else None,
            interrupted=interrupted,
            next_page=page + 1 if page * 30 < sum(counts.values()) else None,
        )


if __name__ == "__main__":
    work(sys.argv[1])
