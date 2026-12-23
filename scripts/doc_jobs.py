"""Recoverable per-file download jobs. No credentials or signed URLs in job records."""

from contextlib import contextmanager, closing
from pathlib import Path
import hashlib
import secrets
import sqlite3
import subprocess
import sys
import time

import auth
import platform_store as store
from control import parse_address, address
from documents import project, verify
from folder_download import component
from rdapi import check, version


def owner():
    session = auth.load()
    # Include the current login generation so another session cannot resume old tasks.
    return hashlib.sha256(
        (store.TARGET + "|" + str(session["crmId"]) + "|" + auth.generation()).encode()
    ).hexdigest()


@contextmanager
def database():
    home = store.state_dir()
    home.mkdir(parents=True, exist_ok=True)
    with closing(
        sqlite3.connect(home / "downloads.sqlite3", isolation_level=None)
    ) as db:
        db.row_factory = sqlite3.Row
        db.executescript("""
        CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, owner TEXT, dest TEXT, state TEXT, worker TEXT, created REAL);
        CREATE TABLE IF NOT EXISTS items (job TEXT, seq INTEGER, address TEXT, state TEXT, file TEXT,
            bytes INTEGER, error TEXT, PRIMARY KEY(job,seq));
        """)
        yield db


def start(addresses, destination="", background=False):
    check(addresses and len(set(addresses)) == len(addresses), "文件地址不能为空或重复")
    ids = [parse_address(a) for a in addresses]
    check(len({i[:2] for i in ids}) == 1, "每个任务限同一组织、同一项目")
    uid = owner()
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
    opts = dict(
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    if store.WINDOWS:
        opts["creationflags"] = (
            subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        )
    else:
        opts["start_new_session"] = True
    subprocess.Popen(
        [sys.executable, "-B", "-X", "utf8", str(Path(__file__).resolve()), job], **opts
    )


def lookup(db, job, uid):
    row = db.execute("SELECT * FROM jobs WHERE id=? AND owner=?", (job, uid)).fetchone()
    check(row, "当前登录会话无此下载任务")
    return row


def work(job):
    uid = owner()
    worker = secrets.token_hex(12)
    with database() as db:
        task = lookup(db, job, uid)
        if not db.execute(
            "UPDATE jobs SET state='running',worker=? WHERE id=? AND state='queued'",
            (worker, job),
        ).rowcount:
            return
        for row in db.execute(
            "SELECT * FROM items WHERE job=? AND state='pending' ORDER BY seq", (job,)
        ).fetchall():
            if owner() != uid:
                return
            db.execute("BEGIN IMMEDIATE")
            current = lookup(db, job, uid)
            if current["state"] != "running" or current["worker"] != worker:
                db.rollback()
                return
            db.execute(
                "UPDATE items SET state='running' WHERE job=? AND seq=?",
                (job, row["seq"]),
            )
            db.commit()
            try:
                org, pid, parent, fid, name, v = parse_address(row["address"])
                component(name)
                with project(org, pid) as api:
                    check(owner() == uid, "登录已变化")
                    r = api.file(parent, fid)
                    check(address(api, r) == row["address"], "文件版本或位置已变化")
                    dest = Path(task["dest"]) / str(row["seq"])
                    check(
                        not dest.is_symlink() and not Path(task["dest"]).is_symlink(),
                        "本地路径异常",
                    )
                    verify(api)
                    out = api.download(r, str(dest))
                    after = api.file(parent, fid)
                    check(
                        after["docId"] == r["docId"] and version(after) == v,
                        "下载期间版本变化，请核实本机文件",
                    )
                values = ("complete", out["file"], out["bytes"], None)
            except Exception as exc:
                reason = (
                    str(exc)[:150]
                    if isinstance(exc, (RuntimeError, ValueError))
                    else type(exc).__name__
                )
                values = ("failed", None, 0, reason)
            db.execute(
                "UPDATE items SET state=?,file=?,bytes=?,error=? WHERE job=? AND seq=? AND state='running' AND EXISTS(SELECT 1 FROM jobs WHERE id=? AND worker=?)",
                (*values, job, row["seq"], job, worker),
            )
        failed = db.execute(
            "SELECT count(*) FROM items WHERE job=? AND state='failed'", (job,)
        ).fetchone()[0]
        db.execute(
            "UPDATE jobs SET state=? WHERE id=? AND worker=? AND state='running'",
            ("partial" if failed else "complete", job, worker),
        )


def manage(action, job="", page=1):
    uid = owner()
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
            db.execute(
                "UPDATE jobs SET state=? WHERE id=?",
                ("paused" if action == "pause" else "cancelled", job),
            )
        elif action in ("resume", "retry"):
            check(
                state in ("paused", "partial", "queued"),
                "请先暂停任务，已取消的任务不可重启",
            )
            # If interrupted mid-write, existing files are never overwritten on recovery.
            db.execute(
                "UPDATE items SET state='pending' WHERE job=? AND state='running'",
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
        result = lookup(db, job, uid)
        counts = {
            x[0]: x[1]
            for x in db.execute(
                "SELECT state,count(*) FROM items WHERE job=? GROUP BY state", (job,)
            )
        }
        items = db.execute(
            "SELECT seq,address,state,file,bytes,error FROM items WHERE job=? ORDER BY seq LIMIT 30 OFFSET ?",
            (job, (page - 1) * 30),
        )
        return dict(
            job_id=job,
            status=result["state"],
            counts=counts,
            directory=result["dest"],
            page=page,
            items=[dict(r) for r in items],
            next_page=page + 1 if page * 30 < sum(counts.values()) else None,
        )


if __name__ == "__main__":
    work(sys.argv[1])
