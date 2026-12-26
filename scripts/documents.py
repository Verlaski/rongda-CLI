"""Project-document reads shared by the MCP and both standalone packages."""

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import auth
from control import address
from locator import batch_targets, matches_target
from rdapi import API, check, pick, rows, version

BASE = "/doc/project/"
SEARCH = BASE + "v345/queryFileByCondition"
from doc_contract import TYPES, scope_matches

EMPTY = " 返回 -504 查询结果为空"


@contextmanager
def project(org, pid):
    check(org > 0 and pid > 0, "组织与项目编号必须为正")
    epoch = auth.generation()
    api = API(org, pid)
    try:
        api.epoch = epoch
        api.external = auth.external_login()
        verify(api)
        yield api
        verify(api)
    finally:
        api.client.close()


def verify(api):
    check(api.epoch == auth.generation(), "账号已变化，请重新查询")
    external = auth.external_login()
    check(vars(api).get("external", external) == external, "登录方式已变化")
    if external:
        session = auth.load()
        check(all(str(session.get(k)) == api.h.get(k) for k in ("crmId", "token")),
              "账号已变化，请重新查询")


def identity(api):
    return dict(org_id=int(api.h["orgId"]), project_id=int(api.h["projectId"]))


def listing(api, path, data, **kw):
    try:
        result = api.post(path, data, **kw)
    except ValueError as e:
        if str(e).strip() == path + EMPTY:
            return [], 0
        raise
    total = None
    if isinstance(result, dict):
        total = result.get("totalElements", result.get("total"))
        if total is not None:
            total = int(total)
        if total == 0 and result.get("list", []) is None:
            return [], 0
    return rows(result), total


def node(api, fid, folder=None):
    check(fid > 0, "请传入有效的目录行 ID")
    r = api.post(BASE + "get", {"id": fid})
    check(
        r
        and int(r["id"]) == fid
        and str(r.get("projectId")) == api.h["projectId"]
        and scope_matches(r, api.h["orgId"])
        and r.get("docType") in (0, 1)
        and not r.get("delFlag"),
        "对象不存在、已删除或不属于当前项目",
    )
    if folder is not None:
        check(r["docType"] == int(folder), "文件或目录类型不正确")
    return r


def breadcrumb(api, parent, cache):
    path, seen = [], set()
    while parent:
        check(parent not in seen, "目录循环")
        seen.add(parent)
        if parent not in cache:
            cache[parent] = node(api, parent, True)
        folder = cache[parent]
        path.append(folder["docName"])
        parent = int(folder["parentId"])
    return path[::-1]


def _prefetch_paths(api, selected, cache):
    """Fetch each distinct ancestor once, in parallel across independent paths."""
    def fetch(fid):
        verify(api)
        return node(api, fid, True)

    frontier = {int(r["parentId"]) for r in selected} - {0}
    visited = set()
    with ThreadPoolExecutor(max_workers=5) as pool:
        while frontier:
            missing = sorted(frontier - cache.keys())
            load = pool.map if len(missing) > 1 else map
            cache.update(zip(missing, load(fetch, missing)))
            visited.update(frontier)
            frontier = {int(cache[f]["parentId"]) for f in frontier} - visited - {0}
    # breadcrumb still checks each chain for cycles before returning it.


def item(api, r, cache, *, include_path=True):
    check(str(r["projectId"]) == api.h["projectId"], "搜索结果项目不一致")
    info = pick(
        r,
        "id",
        "parentId",
        "docName",
        "docType",
        "docSize",
        "updateTime",
        "updateUserName",
        "updateBy",
    )
    if (
        not info.get("updateUserName")
        and r.get("createBy")
        and r["createBy"] == r.get("updateBy")
    ):
        info["updateUserName"] = r.get("createUserName")
    if include_path:
        info["path"] = "/".join(breadcrumb(api, int(r["parentId"]), cache) + [r["docName"]])
    if r["docType"] == 0:
        info.update(version=version(r), address=address(api, r))
    return info


def search(
    org,
    pid,
    name="",
    content="",
    kind="",
    folder=0,
    since="",
    until="",
    editor="",
    page=0,
    size=30,
    count_only=False,
    include_path=True,
):
    """Run server search without creating a mirror. Filter editor across all pages."""
    check(0 < size <= 100 and page >= 0 and folder >= 0, "分页或目录参数错误")
    check(kind in ("", *TYPES), "不支持的文件类型")
    check(
        any([name.strip(), content.strip(), kind, since, until, editor.strip()]),
        "至少指定一个检索条件",
    )
    data = dict(
        projectId=pid,
        parentId=0,
        queryDirId=folder,
        isSearch=True,
        docName=name,
        docContent=content,
        suffixList=TYPES.get(kind, []),
    )
    if since or until:
        since = since or "1970-01-01"
        until = until or datetime.now(timezone(timedelta(hours=8))).date().isoformat()
    for field, day in [("beginTime", since), ("endTime", until)]:
        if day:
            stamp = datetime.strptime(day, "%Y-%m-%d").replace(
                tzinfo=timezone(timedelta(hours=8))
            )
            data[field] = int(
                (stamp + timedelta(days=int(field == "endTime"))).timestamp() * 1000
            )
            data["timeQueryType"] = 7
    if since and until:
        check(data["beginTime"] < data["endTime"], "起止日期错误")
    with project(org, pid) as api:
        cache = {}
        if folder:
            cache[folder] = node(api, folder, True)
        selected = []
        seen = set()
        current, limit = (0, 300) if editor else (page, size)
        if count_only and not editor:
            current, limit = 0, 1
        matched = unknown = 0
        while True:
            verify(api)
            batch, total = listing(api, SEARCH, data, pageNo=current, pageSize=limit)
            check(total is not None, "原生搜索缺少总数，无法确认结果")
            check(all(str(r.get("projectId")) == api.h["projectId"]
                      and scope_matches(r, api.h["orgId"])
                      for r in batch), "搜索结果项目不一致")
            if not editor:
                matched = total
                selected = batch
                break
            for r in batch:
                check(r["id"] not in seen, "检索分页出现重复项，请刷新")
                seen.add(r["id"])
                user = r.get("updateUserName") or (
                    r.get("createUserName")
                    if r.get("createBy") == r.get("updateBy")
                    else ""
                )
                if not user and not editor.isdecimal():
                    unknown += 1
                if editor.casefold() in (user or "").casefold() or editor == str(
                    r.get("updateBy")
                ):
                    if not count_only and page * size <= matched < (page + 1) * size:
                        selected.append(r)
                    matched += 1
            if len(seen) >= total:
                break
            check(batch, "检索分页未完整返回")
            current += 1
        if include_path and not count_only and selected:
            _prefetch_paths(api, selected, cache)
        results = [] if count_only else [
            item(api, r, cache, include_path=include_path) for r in selected
        ]
        names = Counter(r["docName"].casefold() for r in results)
        for r in results:
            if names[r["docName"].casefold()] > 1:
                r["same_name_on_page"] = True
        return dict(
            **identity(api),
            scope_folder=folder,
            engine="荣大原生检索",
            total=matched,
            unresolved_editors=unknown,
            page=page,
            next_page=page + 1
            if not count_only and (page + 1) * size < matched
            else None,
            count_only=count_only,
            items=results,
        )


def tree(org, pid, parent=0, depth=1):
    check(depth > 0 and parent >= 0, "层数应大于零，目录编号不能为负")
    with project(org, pid) as api:
        if parent:
            node(api, parent, True)
        def children(fid):
            verify(api)
            return listing(api, BASE + "queryDir", dict(projectId=pid, parentId=fid))[0]

        frontier, seen, result = [parent], {parent}, []
        with ThreadPoolExecutor(max_workers=5) as pool:
            for level in range(1, depth + 1):
                following = []
                load = pool.map if len(frontier) > 1 else map
                for fid, batch in zip(frontier, load(children, frontier)):
                    for r in batch:
                        child = int(r["id"])
                        check(int(r["projectId"]) == pid and int(r["parentId"]) == fid
                              and scope_matches(r, api.h["orgId"])
                              and child > 0 and child not in seen and r["docType"] in (1, 2),
                              "目录重复或归属异常")
                        seen.add(child)
                        result.append(dict(**pick(r, "id", "parentId", "docName"), level=level, docType=1))
                        if r["docType"] == 1:
                            following.append(child)
                if not following:
                    break
                frontier = following
        return dict(
            **identity(api),
            parent_id=parent,
            depth=depth,
            items=result,
            total=len(result),
        )


def details(org, pid, fid):
    with project(org, pid) as api:
        r = node(api, fid)
        info = item(api, r, {})
        if r["docType"]:
            meta = api.post(BASE + "getFileInfo", dict(fileId=fid, selectType=3))
            info.update(
                pick(
                    meta, "fileSum", "docSum", "docSize", "createUserName", "createTime"
                )
            )
        else:
            meta = api.post(BASE + "getDocAttributeInfo", pick(r, "id", "docId"))
            check(meta["id"] == fid and meta["docId"] == r["docId"], "文档属性归属异常")
            info.update(
                pick(
                    meta,
                    "docLockStatus",
                    "createTimeStr",
                    "createByUserName",
                    "updateByUserName",
                    "docSize",
                )
            )
            info.update(control_state(api, r))
        return dict(**identity(api), **flags(api, fid), **info)


def control_state(api, r):
    from control import live

    state = live(api, r)
    if state.get("lockType") == 3:
        raw = api.post(
            "/doc/online/edit/getOnlineEditUser",
            dict(
                docId=r["docId"],
                version=r["docVersionNumber"],
                docSource=0,
                orgId=int(api.h["orgId"]),
            ),
        )
        state["online_since"] = raw.get("beginDate")
        state["editors"] = [
            pick(u, "userName", "name")
            for u in raw.get("userList") or []
            if isinstance(u, dict)
        ]
    return dict(live_state=state)


def flags(api, fid):
    result = api.post(
        BASE + "otherDocStatus", dict(projectId=int(api.h["projectId"]), idSet=[fid])
    )
    return pick(
        result[str(fid)],
        "reminder",
        "docNoteSum",
        "isLink",
        "indexIsLink",
        "taskIsLink",
    )


def records_with(api, kind, fid=0, page=1, size=30, keyword=""):
    check(1 <= size <= 100 and page >= 1, "记录页码从 1 开始，每页 1 到 100 项")
    pid = int(api.h["projectId"])
    kw = dict(pageNo=page, pageSize=size)
    if kind == "recycle":
        path = BASE + "recycled/queryRecycleds"
        d = dict(docName=keyword, sourceType=0, projId=pid, userIds=[])
        fields = "id fileId docName size type delTime userName filePath recycleStatus"
    elif kind == "favorites":
        path = "/global/favorite/v420/getList"
        d = dict(crmId=int(api.h["crmId"]), suffixTypeList=[])
        fields = "id fileId docId name docType docSource projectId orgId"
    else:
        r = node(api, fid)
        if kind == "shares":
            path = "/doc/link/v560/queryDocShareRecords"
            d = dict(id=fid, docSource=0)
            fields = "id docName createTime createUserName endTime status validTime"
        elif kind == "notes":
            check(not r["docType"], "备注仅支持文件")
            path = BASE + "queryFileRemark"
            d = dict(sourceFlag=0, docId=r["docId"])
            fields = "id content createTime userName createUserName createBy updateTime"
        elif kind == "activity":
            check(not r["docType"], "日志仅支持文件")
            path = "/doc/log/queryDocLog"
            # This route calls the directory row ID docId.
            d = dict(pageNum=page - 1, pageSize=size, docId=fid, docSource=0)
            kw = {}
            fields = "id createTime content userName docVersion actionType docName"
        else:
            raise ValueError("记录类型无效")
    batch, total = listing(api, path, d, **kw)
    if kind == "activity":
        check(
            all(
                str(x.get("orgId")) == api.h["orgId"]
                and str(x.get("projectId")) == str(pid)
                and str(x.get("docId")) == str(fid)
                and str(x.get("docSource")) == "0"
                for x in batch
            ),
            "日志归属不一致，不展示",
        )
    more = page * size < total if total is not None else len(batch) == size
    if kind == "favorites":
        batch = [
            r
            for r in batch
            if str(r.get("orgId")) == api.h["orgId"]
            and str(r.get("projectId")) == str(pid)
            and str(r.get("docSource")) == "0"
        ]
        total = None
    return dict(
        **identity(api),
        kind=kind,
        page=page,
        total=total,
        next_page=page + 1 if more else None,
        items=[pick(r, *fields.split()) for r in batch],
    )


def records(org, pid, kind, fid=0, page=1, size=30, keyword=""):
    with project(org, pid) as api:
        return records_with(api, kind, fid, page, size, keyword)


def papers(org, pid, parent=0, page=0, size=30):
    check(0 < size <= 100 and page >= 0 and parent >= 0, "底稿分页或目录无效")
    with project(org, pid) as api:
        batch, total = listing(
            api,
            "/doc/paper/query",
            dict(docContent="", parentId=parent, projectId=pid),
            pageNo=page,
            pageSize=size,
        )
        check(
            all(str(r.get("projectId", pid)) == str(pid) for r in batch), "底稿归属异常"
        )
        return dict(
            **identity(api),
            source="底稿",
            parent_id=parent,
            total=total,
            page=page,
            next_page=page + 1
            if ((page + 1) * size < total if total is not None else len(batch) == size)
            else None,
            items=[
                pick(
                    r,
                    "id",
                    "docName",
                    "docType",
                    "parentId",
                    "docSize",
                    "docVersionNumber",
                    "updateTime",
                )
                for r in batch
            ],
        )


def locks(addresses, enable):
    from control import lock

    parsed = batch_targets(addresses)
    items = []
    with project(*parsed[0][:2]) as api:
        for url, target in zip(addresses, parsed):
            verify(api)
            try:
                parent, fid = target[2:4]
                row = api.file(parent, fid)
                check(matches_target(api, row, target), "文件已变化")
                verify(api)
                status = lock(api, row, enable)["status"]
                items.append(dict(address=url, status=status))
            except Exception as exc:
                items.append(
                    dict(
                        address=url,
                        status="unverified",
                        reason=str(exc)[:140]
                        if isinstance(exc, ValueError)
                        else type(exc).__name__,
                    )
                )
    return dict(
        items=items,
        verified=sum(x["status"] == "verified" for x in items),
        total=len(items),
    )


def diagnose(org, pid):
    """Only read metadata. No trial mutations, downloads or message delivery."""
    result = {}
    with project(org, pid) as api:

        def probe(label, request):
            try:
                verify(api)
                records, total = request()
                result[label] = dict(
                    status="ok", sample_count=len(records), total=total
                )
            except Exception as exc:
                result[label] = dict(status="unavailable", error=type(exc).__name__)

        probe("documents", lambda: api.listing(0, 0, 1))
        probe(
            "directories",
            lambda: listing(api, BASE + "queryDir", dict(projectId=pid, parentId=0)),
        )
        probe(
            "search",
            lambda: listing(
                api,
                SEARCH,
                dict(
                    projectId=pid,
                    parentId=0,
                    isSearch=True,
                    docName="文档",
                    queryDirId=0,
                ),
                pageNo=0,
                pageSize=1,
            ),
        )
        probe(
            "recycle",
            lambda: listing(
                api,
                BASE + "recycled/queryRecycleds",
                dict(docName="", sourceType=0, projId=pid, userIds=[]),
                pageNo=1,
                pageSize=1,
            ),
        )
        probe(
            "papers",
            lambda: listing(
                api,
                "/doc/paper/query",
                dict(docContent="", parentId=0, projectId=pid),
                pageNo=0,
                pageSize=1,
            ),
        )
    return dict(org_id=org, project_id=pid, checks=result, write_tested=False)
