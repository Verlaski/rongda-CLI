"""Concise page statistics. The full rows stay available to the app."""

from collections import Counter


def summarize(result):
    rows = result["items"]
    out = {
        k: result[k]
        for k in (
            "org_id",
            "project_id",
            "parent_id",
            "file_id",
            "org",
            "project",
            "page",
            "page_size",
            "next_page",
            "pages",
            "state",
            "keyword",
        )
        if k in result
    }
    out.update(
        view="outline",
        logged_in=True,
        environment=result.get("environment"),
        kind=result["view"],
        total=result["total"],
        shown=len(rows),
    )
    if result["view"] == "files":
        states = Counter(item.get("state") or "状态未知" for item in rows if item["docType"] == 0)
        out.update(
            folders=sum(item["docType"] == 1 for item in rows),
            files=sum(states.values()),
            file_states=dict(states),
            scope="total 是目录总项数，其他统计仅含本页筛选结果",
        )
    elif result["view"] == "versions":
        out.update(
            name=result["source"].get("docName"),
            next_page=result["page"] + 1 if result["page"] < result["pages"] else None,
        )
        for key, item in zip(("first", "last"), [rows[0], rows[-1]] if rows else []):
            out[key] = {"version": item.get("docVersionNumber"), "time": item.get("versionTime")}
    else:
        raise ValueError("仅目录和历史支持摘要")
    return out


def receipt(data):
    """Shorten only successful receipts. Preserve every failed or uncertain item."""
    from pathlib import Path
    from urllib.parse import parse_qs, urlsplit

    def keep(row, *keys):
        return {k: row[k] for k in keys if k in row}

    rows = data.get("results") or data.get("items")
    if not rows or data.get("next_page") or data.get("failures") or data.get("warning"):
        return data
    if any(
        r.get("message") or r.get("origin_warning") or r.get("error") or r.get("warning") for r in rows
    ):
        return data
    status = data.get("status")
    if data.get("view") == "edit" and status in ("ready", "completed"):
        accepted = ("ready",) if status == "ready" else ("verified", "unchanged")
        if not all(r.get("status") in accepted for r in rows):
            return data
        if status == "completed" and any(r.get("cloud_state") != "未锁定" for r in rows):
            return data
        fields = ("local_path",) if status == "ready" else ("new_version", "crc64", "cloud_state")
        result = keep(data, "view", "session_id", "status", "project", "logged_in", "draft_only")
        result["items"] = [keep(r, "id", "name", "version", "status", *fields) for r in rows]
        return result
    if status == "verified" and len(rows) == data.get("verified_count") == data.get("total"):
        if any(r.get("status") != "verified" or not r.get("version") or not r.get("path") for r in rows):
            return data
        result = keep(data, "status", "total", "verified_count")
        result["results"] = [
            dict(keep(r, "id", "version", "status", "crc64"), name=Path(r["path"]).name) for r in rows
        ]
        return result
    if status == "complete" and data.get("counts") == {"complete": len(rows)}:
        if any(r.get("state") != "complete" for r in rows):
            return data
        result = keep(data, "status", "job_id", "counts", "directory")
        try:
            result["items"] = [
                dict(
                    seq=r["seq"],
                    bytes=r["bytes"],
                    relative_path=str(Path(r["file"]).relative_to(data["directory"])),
                    version=parse_qs(urlsplit(r["address"]).query)["version"][0],
                )
                for r in rows
            ]
        except (KeyError, ValueError, TypeError, IndexError):
            return data
        return result
    return data
