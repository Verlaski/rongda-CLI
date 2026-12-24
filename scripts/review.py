"""Retain one pending review per OS user across independent CLI commands within one installation."""
from dataclasses import asdict
import json
import sqlite3
from contextlib import closing

import platform_store as store
if store.WINDOWS:
    import win32crypt
import control


def _database():
    directory = store.review_dir()
    directory.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(directory / "review.db", isolation_level=None)
    db.execute("CREATE TABLE IF NOT EXISTS review (slot INTEGER PRIMARY KEY, id TEXT, payload BLOB)")
    return db


def invalidate():
    with store.session_lock():
        if store.MAC:
            store.delete_secret(store.REVIEW)
        else:
            with closing(_database()) as db:
                db.execute("DELETE FROM review")


def prepare(address, local_file, remark=""):
    if store.MAC:
        with store.session_lock():
            store.delete_secret(store.REVIEW)
        info=control.proposal(address,local_file,remark,cli=True)
        if 'request_id' not in info:return info
        rid=info["request_id"]
        item=control.pending.pop(rid)
        with store.session_lock():
            if item.generation!=control.auth.generation():
                raise ValueError("登录状态已变化，请重新预检")
            store.write_secret({"id":rid,"proposal":asdict(item)},store.REVIEW)
        return info
    # A new preflight revokes the old one even if the new file fails validation.
    with closing(_database()) as db:
        db.execute("DELETE FROM review")
        info = control.proposal(address, local_file,remark,cli=True)
        if 'request_id' not in info:return info
        rid = info["request_id"]
        item = control.pending.pop(rid)
        data = json.dumps(asdict(item), ensure_ascii=False).encode("utf8")
        blob = win32crypt.CryptProtectData(data, "Rongda CLI", rid.encode(), None, None, 1)
        db.execute("INSERT OR REPLACE INTO review VALUES(1,?,?)", (rid, blob))
        return info


def finish(rid, reply, decision):
    if not rid.strip() or not reply.strip() or decision not in ("cancel", "confirm"):
        raise ValueError("需要有效预检编号、用户原话和明确决定")
    if store.MAC:
        with store.session_lock():
            data=json.loads(store.read_secret(store.REVIEW) or "{}")
            if data.get("id")!=rid:
                raise ValueError("预检已失效，请重新预检")
            store.delete_secret(store.REVIEW)
        if decision=="cancel":
            return {"status":"cancelled","message":"已作废，未上传"}
        control.pending[rid]=control.Proposal(**data["proposal"])
        return control.commit(rid,reply,decision)
    # Consume atomically before any network operation. A second process cannot replay it.
    with closing(_database()) as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT payload FROM review WHERE id=?", (rid,)).fetchone()
        if row is None:
            raise ValueError("本次预检已被替换、取消或使用，请重新预检")
        db.execute("DELETE FROM review WHERE id=?", (rid,))
        db.commit()
    if decision == "cancel":
        return {"status": "cancelled", "message": "已作废，未上传"}
    _, data = win32crypt.CryptUnprotectData(row[0], rid.encode(), None, None, 1)
    control.pending[rid] = control.Proposal(**json.loads(data))
    return control.commit(rid, reply, decision)
