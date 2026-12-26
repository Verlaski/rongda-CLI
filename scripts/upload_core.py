"""Shared file checks and the optional publication lifecycle. No workspace dependency."""

import hashlib
import tempfile
from concurrent.futures import Future
from contextlib import contextmanager
from dataclasses import dataclass, replace
from threading import Lock

from doc_contract import scope_matches


class PhaseLookups:
    """Coalesce concurrent directory reads inside a single preflight, never across phases."""

    def __init__(self, api, targets):
        self.api = api
        self.targets = targets
        self._calls = {}
        self._lock = Lock()

    def once(self, key, read):
        candidate = Future()
        with self._lock:
            first = self._calls.setdefault(key, candidate)
        if first is candidate:
            try:
                first.set_result(read())
            except BaseException as exc:
                first.set_exception(exc)
        return first.result()

    def _read_targets(self, parent, wanted):
        from documents import verify
        from folder_download import pages

        found = {}
        for batch in pages(self.api, parent):
            verify(self.api)
            for row in batch:
                fid = int(row["id"])
                if fid in wanted:
                    found[fid] = row
            if len(found) == len(wanted):
                break
        return found

    def file(self, parent, fid):
        wanted = self.targets[parent]
        if len(wanted) == 1 or not callable(getattr(self.api, "listing", None)):
            return self.api.file(parent, fid)
        rows = self.once(("rows", parent), lambda: self._read_targets(parent, wanted))
        if fid not in rows:
            raise ValueError("该目录下未找到文件，请重新查询列表")
        return rows[fid].copy()


@dataclass(frozen=True)
class FileIdentity:
    project: int
    parent: int
    file_id: int
    document: int
    name: str
    version: str
    ref: str | int | None = None
    size: int | None = None
    org: int | None = None

    def same_file(self, row):
        """Verify the document and its location before querying lock details."""
        if (
            not row
            or not self.document
            or row.get("isLink")
            or row.get("delFlag") not in (None, False, 0, "0")
            or row.get("docType", 0) not in (0, "0")
        ):
            return False
        if self.org is not None and not scope_matches(row, self.org):
            return False
        return (row.get("projectId"), row.get("parentId"), row.get("id"), row.get("docId")) == (
            self.project,
            self.parent,
            self.file_id,
            self.document,
        )

    def matches(self, row, *, detail=False):
        """A detail response may omit storage/size; committed directory rows must prove both."""
        if not self.same_file(row) or row.get("docName") != self.name:
            return False
        if "V" + str(row.get("docVersionNumber")).removeprefix("V") != self.version:
            return False
        for key, expected in (("rfsId", self.ref), ("docSize", self.size)):
            value = row.get(key)
            if detail and value in (None, ""):
                continue
            if expected is not None and (value in (None, "") or str(value) != str(expected)):
                return False
        return True

    def next_version(self, ref, size):
        return replace(self, version=f"V{int(self.version[1:]) + 1}", ref=ref, size=size)


@contextmanager
def snapshot(path, approved_digest, expected_size=None):
    """Stage only a private copy of the approved bytes. MD5 is a Rongda data field."""
    with tempfile.TemporaryFile() as buf, path.open("rb") as src:
        md5 = hashlib.md5(usedforsecurity=False)
        sha = hashlib.sha256()
        while block := src.read(1024 * 1024):
            if buf.write(block) != len(block):
                raise OSError("未能完整暂存文件")
            md5.update(block)
            sha.update(block)
        size = buf.tell()
        if not size or (expected_size is not None and size != expected_size):
            raise ValueError("本地文件大小已变化，请重新预检")
        if sha.hexdigest() != approved_digest:
            raise ValueError("本地内容已变化，请重新预检")
        buf.seek(0)
        yield buf, size, md5.hexdigest()


_hooks = None


def register_origin_hooks(hooks):
    """Pass a ws_origin-compatible module at startup, or None for standalone use."""
    global _hooks
    _hooks = hooks


def guard_new_upload(api, parent, path):
    # First uploads have no cloud document or base version to pass to guard_upload.
    guard = getattr(_hooks, "guard_new_upload", None)
    if guard is not None:
        guard(api, parent, path)


@dataclass(frozen=True)
class Origin:
    hooks: object
    link: object

    def recheck(self, api, row, path):
        if self.hooks.guard_upload(api, row, path) != self.link:
            raise ValueError("来源或冻结状态已变化，请重新预检")

    def submitting(self, ref, size, digest):
        if self.link is not None:
            self.hooks.submitting(self.link, ref, size, digest)

    def published(self, row, digest):
        if self.link is not None:
            try:
                self.hooks.published(self.link, row, digest)
            except Exception:
                return {"origin_warning": "云端已核实，本地来源未更新，请核对，勿重传"}
        return {}


def guard_upload(api, row, path):
    hooks = _hooks
    if hooks is not None:
        return Origin(hooks, hooks.guard_upload(api, row, path))
    return None
