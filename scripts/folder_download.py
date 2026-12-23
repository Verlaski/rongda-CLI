"""Download one project subtree using the same permissions and audit path as a file."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PureWindowsPath
import unicodedata

import auth
import platform_store as store
from rdapi import API, check, permission


def component(name):
    check(isinstance(name, str) and name and not name.endswith((' ', '.'))
          and not any(c in '<>:"/\\|?*' or ord(c) < 32 for c in name)
          and not PureWindowsPath(name).is_reserved(), '名称无法安全保存到本机')
    return name


def pages(api, parent):
    page, seen, expected = 0, set(), None
    while True:
        try:
            batch, total = api.listing(parent, page, 300)
        except ValueError as exc:
            if str(exc).strip() != '/doc/project/query 返回 -504 查询结果为空':
                raise
            batch, total = [], None
        if total is not None:
            check(expected is None or expected == int(total), '目录在下载期间发生变化')
            expected = int(total)
        for item in batch:
            key = int(item['id'])
            check(key > 0 and key not in seen, '分页出现重复项，请刷新目录')
            seen.add(key)
        yield batch
        if expected is not None:
            check(len(seen) <= expected, '目录条目数发生变化')
            if len(seen) == expected:
                return
            check(batch, '目录分页不完整')
        elif len(batch) < 300:
            return
        page += 1


def download_folder(org_id, project_id, folder_id, destination=''):
    check(org_id > 0 and project_id > 0 and folder_id >= 0, '组织、项目或目录编号无效')
    base = Path(destination) if destination else store.downloads()
    check(base.is_absolute(), '请指定本机绝对目录')
    epoch = auth.generation()
    api = API(org_id, project_id)
    try:
        return transfer(api, epoch, folder_id, base)
    finally:
        api.client.close()


def transfer(api, epoch, folder_id, base):
    project = int(api.h['projectId'])

    def active():
        check(auth.generation() == epoch, '登录状态已变化，下载停止')

    def validate(row, parent):
        check(int(row.get('projectId', project)) == project and
              int(row.get('parentId', parent)) == parent, '项目或目录不匹配')
        check(row.get('hasDownBtn') not in (False, 0, '0'), '无下载权限')
        return component(row['docName'])

    if folder_id:
        selected = api.post('/doc/project/get', dict(id=folder_id))
        check(int(selected['id']) == folder_id and int(selected['docType']) == 1
              and int(selected['projectId']) == project, '目标不是本项目的文件夹')
        name = validate(selected, int(selected['parentId']))
        permission(api, selected, 'file_download')
    else:
        name = component(next((p['name'] for p in api.projects() if int(p['id']) == project), None))
    active()
    base.mkdir(parents=True, exist_ok=True)
    index = 1
    while True:
        root = base / (name if index == 1 else f'{name} ({index})')
        try:
            root.mkdir()
            break
        except FileExistsError:
            index += 1

    tasks = [(folder_id, root)]
    visited = {folder_id}
    failures = []
    count = size = directories = 0

    def failed(path, exc):
        reason = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        failures.append(dict(path=str(path.relative_to(root)), reason=reason[:200]))

    def save(job):
        row, target = job
        try:
            active()
            return target, api.download(row, str(target.parent))['bytes']
        except Exception as exc:
            return target, exc

    with ThreadPoolExecutor(max_workers=3) as pool:
        while tasks:
            active()
            parent, directory = tasks.pop()
            names = set()
            try:
                for batch in pages(api, parent):
                    active()
                    files = []
                    for row in batch:
                        target = directory / ('ID-' + str(int(row['id'])))
                        try:
                            filename = validate(row, parent)
                            target = directory / filename
                            key = unicodedata.normalize('NFC', filename).casefold()
                            check(key not in names, '本地同名冲突，已跳过')
                            names.add(key)
                            kind = int(row['docType'])
                            if kind == 1:
                                fid = int(row['id'])
                                check(fid not in visited, '目录重复或循环')
                                visited.add(fid)
                                permission(api, row, 'file_download')
                                target.mkdir()
                                directories += 1
                                tasks.append((fid, target))
                            else:
                                check(kind == 0 and row.get('docId'), '无法识别文件类型')
                                files.append((row, target))
                        except Exception as exc:
                            failed(target, exc)
                    for target, result in pool.map(save, files):
                        if isinstance(result, Exception):
                            failed(target, result)
                        else:
                            size += result
                            count += 1
            except Exception as exc:
                failed(directory, exc)
    active()
    return dict(view='folder_download', environment='生产环境', logged_in=True,
                org_id=int(api.h['orgId']), project_id=project, parent_id=folder_id,
                directory=str(root), folder_name=name, folders=directories, files=count,
                bytes=size, failed=len(failures), failures=failures,
                status=('partial' if count or directories else 'failed') if failures else 'complete')
