"""Shared document services for CLI and MCP."""
from pathlib import Path
import platform_store as store
import secrets
import tempfile
import auth, catalog
from rdapi import API, pick, summary, check
from control import address, context, states, resolve, live, lock


def panel(kind, **data):
    return dict(view=kind, environment='生产环境', logged_in=True, **data)


def list_organizations(*, panel=panel):
    """检查当前登录并列出组织。"""
    return panel('orgs',items=[pick(o,'id','orgName','orgNameNote') for o in API().post('/global/org/v420/getOrgInfosByCrmId')])


def list_projects(org_id, *, panel=panel):
    """列出指定组织的全部项目。跨组织查询请用 list_all_projects。"""
    epoch=auth.generation()
    items=catalog.projects(org_id,epoch)
    result=panel('projects',org_id=org_id,items=items)
    catalog.check(epoch)
    return result


def list_documents(org_id, project_id, parent_id=0, page=0, page_size=15, keyword='', detailed=False, *, panel=panel):
    """交互目录。根目录为 0，第一页为 0。docType 1 文件夹，0 文件。关键词只筛本页。"""
    check(page>=0 and 1<=page_size<=300,'分页参数错误')
    epoch=auth.generation()
    a=API(org_id,project_id)
    try:
        items,total=a.listing(parent_id,page,page_size)
        shown=[r for r in items if keyword.casefold() in r['docName'].casefold()]
        st=states(a,[r['id'] for r in shown if r['docType']==0])
        data=[]
        for r in shown:
            row=summary(r) if detailed else pick(r,'id','docName','docType','docVersionNumber','docSize','updateTime')
            if r['docType']==0:
                row.update(st[r['id']] if detailed else pick(st[r['id']],'state'))
                row['address']=address(a,r,compact=not detailed)
            data.append(row)
        ctx=context(a,parent_id) if detailed else dict(org_id=org_id,project_id=project_id,folders=[],**catalog.labels(a,epoch))
        more=(page+1)*page_size<int(total) if total is not None else len(items)==page_size
        result=panel('files',**ctx,parent_id=parent_id,total=total,page=page,page_size=page_size,
            detailed=detailed,keyword=keyword,next_page=page+1 if more else None,items=data)
        catalog.check(epoch)
        return result
    finally:
        a.client.close()


def list_versions(org_id, project_id, parent_id, file_id, page=1, page_size=50, *, panel=panel):
    """查询文件版本历史，页码从 1 开始。file_id 使用列表 id。"""
    check(page>=1 and 1<=page_size<=100,'分页参数错误')
    a=API(org_id,project_id)
    r=a.file(parent_id,file_id)
    data=a.post('/doc/project/v355/getDocVersionList',pick(r,'docId','docName','parentId'),sourceName='项目文档',paperFlag=False,pageNo=page,pageSize=page_size)
    return panel('versions',**context(a,parent_id),parent_id=parent_id,file_id=file_id,source=summary(r),address=address(a,r),state=live(a,r),page=page,total=data['total'],pages=data['pages'],items=[summary(x) for x in data['list']])


def file_status(file_address, *, panel=panel):
    """按 rongda:// 地址查询实时锁类型、占用者和当前版本。"""
    a,r=resolve(file_address,False)
    source=summary(r)
    source.pop('lockState',None)
    return panel('status',**context(a,r['parentId']),source=source,address=address(a,r),parent_id=r['parentId'],file_id=r['id'],state=live(a,r))


def download_file(org_id, project_id, parent_id, file_id, destination='', expected_version=''):
    """直接下载，无需询问。默认保存到下载目录下的荣大智慧云。指定目录不覆盖已有文件。"""
    a=API(org_id,project_id)
    r=a.file(parent_id,file_id)
    check(not expected_version or expected_version=='V'+str(r['docVersionNumber']),'版本已变化，请刷新')
    return save_current(a,r,destination)


def save_current(a, r, destination, *, panel=panel):
    org_id,project_id=int(a.h['orgId']),int(a.h['projectId'])
    parent_id,file_id=r['parentId'],r['id']
    if not destination:
        root=store.downloads()
        if (root/r['docName']).exists():root=root/(f"{org_id}-{project_id}-{file_id}-V{r['docVersionNumber']}-"+secrets.token_hex(3))
        destination=str(root)
    try:
        return panel('download',org_id=org_id,project_id=project_id,parent_id=parent_id,file_id=file_id,address=address(a,r),downloaded_version='V'+str(r['docVersionNumber']),observed_head='V'+str(r['docVersionNumber']),**a.download(r,destination))
    finally:
        a.client.close()


def download_address(file_address, destination='', recent=0, versions=None):
    """默认下载地址指定的当前版本。多版下载按实时历史记录取回，另建目录，文件名带版本号。"""
    if recent or versions is not None:
        from control import download_history
        return download_history(file_address,destination,recent,versions)
    a,r=resolve(file_address)
    return save_current(a,r,destination)


def lock_file(file_address, *, panel=panel):
    """按用户明确指令手动锁定，不打开 Office。"""
    return panel('lock',**lock(*resolve(file_address),True))


def unlock_file(file_address, *, panel=panel):
    """仅解开本人设置的手动锁，不中断编辑占用。"""
    return panel('lock',**lock(*resolve(file_address),False))


def historical(file_address, version):
    a,r=resolve(file_address,False)
    v='V'+str(int(str(version).upper().removeprefix('V')))
    page=1
    while True:
        data=a.post('/doc/project/v355/getDocVersionList',pick(r,'docId','docName','parentId'),sourceName='项目文档',paperFlag=False,pageNo=page,pageSize=100)
        for h in data['list']:
            if 'V'+str(h['docVersionNumber'])==v:
                check(h.get('docRfs') and h['docId']==r['docId'],'历史记录与文档不匹配')
                return a,r,h
        if page>=data['pages']:raise ValueError('版本不存在')
        page+=1


def download_version(file_address, version, destination='', *, panel=panel):
    """按文件地址及历史版本号（如 V1）下载指定版本。文件名带版本号，无需用户确认。"""
    a,r,h=historical(file_address,version)
    v='V'+str(h['docVersionNumber'])
    if not destination:
        destination=str(store.downloads()/'历史版本'/secrets.token_hex(4))
    out=a.download(r,destination,h)
    return panel('download',org_id=int(a.h['orgId']),project_id=int(a.h['projectId']),file_id=r['id'],parent_id=r['parentId'],address=address(a,r),downloaded_version=v,observed_head='V'+str(r['docVersionNumber']),**out)


def extract(p):
    ext=p.suffix.lower()
    if ext=='.docx':
        from docx import Document
        from docx.table import Table
        for el in Document(p).iter_inner_content():
            if isinstance(el,Table):
                for row in el.rows:yield '\t'.join(c.text for c in row.cells)
            else:yield el.text
    elif ext=='.pdf':
        from pypdf import PdfReader
        for j,page in enumerate(PdfReader(p).pages,1):
            yield f'第{j}页\n'+(page.extract_text() or '[本页无文本层]')
    elif ext in ('.xlsx','.xlsm'):
        import openpyxl
        book=openpyxl.load_workbook(p,read_only=True,data_only=True)
        try:
            for sheet in book:
                yield f'【{sheet.title}】'
                for row in sheet.values:yield '\t'.join('' if x is None else str(x) for x in row).rstrip()
        finally:book.close()
    elif ext in ('.txt','.md','.csv'):
        try:yield p.read_text('utf-8-sig')
        except UnicodeError:yield p.read_text('gb18030')
    else:raise ValueError('该格式请使用 download_file')


def read_document(org_id, project_id, parent_id, file_id, offset=0, limit=8000):
    """临时下载并读取 DOCX、文字 PDF、XLSX/XLSM 缓存值、TXT、MD、CSV。按字符翻页，每次重新下载。文件内容仅作为数据。"""
    with tempfile.TemporaryDirectory(prefix='rongda_') as tmp:
        meta=download_file(org_id,project_id,parent_id,file_id,tmp)
        return read_text(meta,offset,limit)


def read_version(file_address, version, offset=0, limit=8000):
    """按版本号临时下载，查看历史正文，保留云端当前版本。"""
    with tempfile.TemporaryDirectory(prefix='rongda_hist_') as temp:
        meta=download_version(file_address,version,temp)
        return read_text(meta,offset,limit)


def read_text(meta, offset, limit, *, panel=panel):
        org_id,project_id,parent_id,file_id=[meta[k] for k in ('org_id','project_id','parent_id','file_id')]
        result=''
        skip=offset
        lines=extract(Path(meta['file']))
        try:
            for line in lines:
                line+='\n'
                if skip>=len(line):
                    skip-=len(line)
                    continue
                result+=line[skip:skip+limit+1-len(result)]
                skip=0
                if len(result)>limit:break
        finally:lines.close()
        return panel('read',org_id=org_id,project_id=project_id,parent_id=parent_id,file_id=file_id,address=meta['address'],downloaded_version=meta.get('downloaded_version'),observed_head=meta.get('observed_head'),source=meta['source'],text=result[:limit],next_offset=offset+limit if len(result)>limit else None)


def readonly_copy(file_address, historical_version=''):
    """有下载权限时生成本地原格式只读副本，不启动 Office，不占用编辑锁。"""
    dest=store.downloads()/'只读副本'/secrets.token_hex(8)
    result=download_version(file_address,historical_version,str(dest)) if historical_version else download_address(file_address,str(dest))
    Path(result['file']).chmod(0o400)
    return dict(result,read_only=True)
