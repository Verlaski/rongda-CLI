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
    import doc_actions
    doc_actions.invalidate("cli")


def _publish(rid, item):
    """The shared CLI lock already protects the reservation and this write."""
    if store.MAC:
        store.write_secret({"id":rid,"proposal":asdict(item)},store.REVIEW)
        return
    data = json.dumps(asdict(item), ensure_ascii=False).encode("utf8")
    blob = win32crypt.CryptProtectData(data, "Rongda CLI", rid.encode(), None, None, 1)
    with closing(_database()) as db:
        db.execute("INSERT OR REPLACE INTO review VALUES(1,?,?)", (rid, blob))


def prepare(address, local_file, remark="", *, submit=False):
    return control.proposal(address, local_file, remark, submit=submit,
                            channel="cli", publish=_publish)


def finish(rid, reply, decision):
    if not rid.strip() or not reply.strip() or decision not in ("cancel", "confirm"):
        raise ValueError("需要有效预检编号、用户原话和明确决定")
    # Consume atomically before any network operation. Never transfer CLI state into MCP.
    with store.session_lock():
        if store.MAC:
            data=json.loads(store.read_secret(store.REVIEW) or "{}")
            if data.get("id")!=rid:
                raise ValueError("预检已失效，请重新预检")
            store.delete_secret(store.REVIEW)
            payload=data.get("proposal")
        else:
            with closing(_database()) as db:
                db.execute("BEGIN IMMEDIATE")
                row = db.execute("SELECT payload FROM review WHERE id=?", (rid,)).fetchone()
                if row is None:
                    raise ValueError("本次预检已被替换、取消或使用，请重新预检")
                db.execute("DELETE FROM review WHERE id=?", (rid,))
                db.commit()
            if decision=="confirm":
                _, data = win32crypt.CryptUnprotectData(row[0], rid.encode(), None, None, 1)
                payload=json.loads(data)
    if decision=="cancel":
        return {"status":"cancelled","message":"已作废，未上传"}
    return control.decide_version(control.Proposal(**payload),reply,decision)
