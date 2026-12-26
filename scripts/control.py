"""Live document state, addresses and one-use version proposals."""
import re,hashlib,threading
from dataclasses import dataclass
from pathlib import Path
import auth
from rdapi import API,check,pick,version,summary,upload,operation_log,UploadBlocked
from urllib.parse import quote,unquote

def address(a,r,compact=False):
    name=r['docName']
    # Keep Chinese letters readable; always escape delimiters, percent and whitespace.
    encoded=''.join(c if c.isalnum() else quote(c,safe='') for c in name) if compact else quote(name,safe='')
    return 'rongda://{orgId}/{projectId}/'.format(**a.h)+f"{r['parentId']}/{r['id']}/"+encoded+'?version='+version(r)

def parse_address(url):
    m=re.fullmatch(r'rongda://(\d+)/(\d+)/(\d+)/(\d+)/([^/?#]+)\?version=(V\d+)',url.strip())
    check(m,'请复制文件的完整 rongda:// 地址')
    return (*map(int,m.groups()[:4]),unquote(m[5]),m[6])

def resolve(url,strict=True):
    org,proj,parent,fid,name,v=parse_address(url)
    a=API(org,proj)
    r=a.file(parent,fid)
    check(r['docName']==name,'文件已改名，请刷新目录')
    if strict:check(version(r)==v,'地址版本已变更，当前为 '+version(r)+'，请刷新目录')
    return a,r

def context(a,parent,*,project_name=None):
    folders=[]
    seen=set()
    while parent:
        check(parent not in seen,'父目录循环')
        seen.add(parent)
        f=a.post('/doc/project/get',dict(id=parent))
        check(f['id']==parent and f['docType']==1 and str(f['projectId'])==a.h['projectId'],'父目录不匹配')
        folders.append(dict(id=parent,name=f['docName']))
        parent=f['parentId']
    project=project_name or next((p['name'] for p in a.projects() if str(p['id'])==a.h['projectId']),None)
    check(project,'项目不存在或不可见')
    return dict(org_id=int(a.h['orgId']),project_id=int(a.h['projectId']),project=project,folders=folders[::-1])

def states(a,ids):
    # 普通目录的 lockState 可能为空。只把实时状态明确为 False 的文件视作未锁定。
    if not ids:return {}
    raw=a.post('/doc/project/auditAndLockDocStatus',dict(idSet=ids,projectId=int(a.h['projectId'])))
    out={}
    for i in ids:
        d=raw.get(str(i)) or {}
        kind=d.get('lockType')
        free=d.get('lockState') is False and kind is None and not d.get('lockUserId')
        state='未锁定' if free else '状态未知'
        if d.get('lockState') is True:
            state={0:'本地编辑',1:'手动锁定',2:'系统锁定',3:'在线编辑'}.get(kind,'已锁定')
        out[i]=dict(pick(d,'lockState','lockType','lockUserId','auditStatus'),state=state)
    return out

def live(a,r):
    s=states(a,[r['id']])[r['id']]
    if s.get('lockState'):
        detail=a.post('/doc/lock/doc/getDocLockInfo',dict(docId=r['docId'],catalogSource='')) or {}
        if detail.get('lockType') is not None:check(s.get('lockType')==detail['lockType'],'锁状态正在改变，请刷新')
        s.update(pick(detail,'userName','lockTime'))
        if detail.get('userId') and not s.get('lockUserId'):s['lockUserId']=detail['userId']
    return s

def writable(a,r,checked=None):
    s=checked if checked is not None else live(a,r)
    check(s['state']=='未锁定','禁止上传，'+s['state']+' '+str(s.get('userName') or ''))
    check(s.get('auditStatus') not in (None,0,1,6,8),'审核状态不允许更新或未能核实')
    a.post('/doc/project/docStatus',dict(ids=[r['id']],doType=2))

def lock(a,r,enable):
    s=live(a,r)
    if enable:
        check(s['state']=='未锁定' and s.get('auditStatus') not in (None,0,1,6,8),'当前不可锁定，'+s['state'])
    else:
        check(s['state']=='手动锁定' and str(s.get('lockUserId'))==a.h['userId'],'只允许解除本人设置的手动锁，不解除编辑占用、系统锁或他人的锁')
    ctx=context(a,r['parentId'])
    before=live(a,r)
    check(before==s and a.file(r['parentId'],r['id'])['docVersionNumber']==r['docVersionNumber'],'文件状态变化，请重查')
    data=pick(r,'id','docId')
    if enable:data.update(projId=ctx['project_id'])
    a.post('/doc/project/'+('setDocLock' if enable else 'v300/setDocUnLock'),data,sourceName='项目文档',projectName=ctx['project'])
    after=live(a,r)
    ok=after['state']==('手动锁定' if enable else '未锁定')
    return dict(ctx,status='verified' if ok else 'unverified',source=summary(r),before=s,after=after,address=address(a,r))

@dataclass(frozen=True)
class Proposal:
    url: str
    local: str
    digest: str
    context: dict
    account: str
    document: int
    previous: str
    generation: str = ""
    remark: str = ""
    base_ref: str | int | None = None


# 仅保留最近一次预检，避免换稿后误用前一份确认。编号只做关联，不代表用户同意。
pending: dict[str,Proposal]={}
mutex=threading.Lock()
def proposal(url,local_file,remark='',*,submit=False,channel=None,publish=None):
    import doc_actions
    channel=channel or doc_actions.CHANNEL
    nonce=doc_actions.reserve(channel)
    epoch=auth.generation()
    remark=operation_log(remark)
    path=Path(local_file)
    check(path.is_absolute(),'请传入本地绝对路径')
    path=path.resolve(strict=True)
    org_id,pid,parent,fid,name,ver=parse_address(url)
    a=API(org_id,pid)
    try:
        check((a.h["orgId"],a.h["projectId"])==(str(org_id),str(pid)),"组织或项目不匹配")
        r=a.file(parent,fid)
        try:
            info=upload(a,parent,fid,name,ver,str(path),False,remark=remark,row=r)
        except UploadBlocked as exc:
            return dict(exc.details,address=url,local_file=str(path),target=summary(r))
        ctx=context(a,parent,project_name=info['project'])
        org=next(x['orgName'] for x in a.post('/global/org/v420/getOrgInfosByCrmId') if str(x['id'])==a.h['orgId'])
        full='/'.join([org,ctx['project']]+[x['name'] for x in ctx['folders']]+[name])
        with path.open('rb') as f:digest=hashlib.file_digest(f,'sha256').hexdigest()
        item=Proposal(url,str(path),digest,ctx,a.h['crmId'],r['docId'],ver,epoch,remark,r.get('rfsId'))
    finally:
        if getattr(a,"client",None) is not None:a.client.close()
    # Revoke older work at entry, then publish only if no newer preflight has started.
    with doc_actions.review_lock(channel):
        check(epoch==auth.generation(),'登录状态已变化，请重新预检')
        doc_actions.consume_reservation(channel,nonce)
        if not submit:
            if publish is None:
                pending[nonce]=item
            else:
                publish(nonce,item)
    if submit:
        return _submit_version(item)
    info.update(ctx,org=org,address=url,remote_path=full,from_version=ver,
                to_version='V'+str(int(ver[1:])+1),request_id=nonce,
                message='仅预检，未上传。请核对两端文件与版本，直接在对话中回复是否上传。')
    return info


def commit(request_id, user_reply, decision):
    # 语义判断由能看到真实对话的 Agent 完成。服务端只接收显式决定，不能从普通文本认证发言人。
    check(decision in ('confirm','cancel') and isinstance(user_reply,str) and user_reply.strip(),
          '请等待用户对本次预检明确表态')
    with mutex:
        item=pending.pop(request_id,None)
    check(item,'预检已替换、已使用或会话已重启，请重新预检')
    return decide_version(item,user_reply,decision)


def decide_version(item,user_reply,decision):
    if decision=='cancel':
        return dict(status='cancelled',message='已取消本次预检，未上传。')
    # 不要求固定肯定词。宿主误标为 confirm 时，额外拦截明显的疑问、拒绝和暂缓指令。
    check(not re.search(r'[?？]|取消|先别|不要|别传|不传|不行|不可以|不同意|不确认|暂停|等等|等一下|等会|稍后|再说|换一|是否|吗[。！!\s]*$|\b(no|wait|cancel|stop)\b',user_reply,re.I),
          '回复包含疑问或保留意见，未上传。请澄清后重新预检')
    return _submit_version(item)


def _submit_version(item):
    check(item.generation==auth.generation(),'登录已切换或退出，请重新预检')
    check(item.remark==operation_log(item.remark),'操作日志格式已更新，请重新预检')
    org,pid,parent,fid,name,ver=parse_address(item.url)
    a=API(org,pid)
    try:
        check((a.h["orgId"],a.h["projectId"])==(str(org),str(pid)),"组织或项目不匹配")
        r=a.file(parent,fid)
        check(r['docName']==name and version(r)==ver,'文件名或版本已变化，请重新预检')
        check(a.h['crmId']==item.account and r['docId']==item.document and
              context(a,parent)==item.context,'账号、项目、路径或文件已变化，请重新预检')
        return upload(a,parent,fid,name,item.previous,item.local,True,row=r,
                      project_name=item.context['project'],expected_ref=item.base_ref,
                      approved_digest=item.digest,expected_doc_id=item.document,
                      expected_generation=item.generation,remark=item.remark)
    finally:
        if getattr(a,"client",None) is not None:a.client.close()


def download_history(url, destination, recent=0, versions=None):
    """Pin version records before starting any transfers."""
    from concurrent.futures import ThreadPoolExecutor
    import platform_store as store
    import tempfile
    check((recent > 0 and versions is None) or (recent == 0 and versions),
          "请指定最近版本数量或版本列表，二选一")
    wanted = []
    for label in versions or []:
        check(re.fullmatch(r"[vV]?[1-9][0-9]*",label),"版本号格式错误")
        wanted.append("V"+label.upper().removeprefix("V"))
    check(len(set(wanted))==len(wanted),"不能重复指定版本")
    epoch = auth.generation()
    a,r = resolve(url,False)
    try:
        def verify():
            check(epoch==auth.generation(),"账号已变化，停止下载")
        selected = {}
        page = 1
        while True:
            verify()
            data=a.post('/doc/project/v355/getDocVersionList',pick(r,'docId','docName','parentId'),
                        sourceName='项目文档',paperFlag=False,pageNo=page,pageSize=100)
            previous=len(selected)
            for item in data['list']:
                label=version(item)
                check(item['docId']==r['docId'] and re.fullmatch(r"V[1-9][0-9]*",label),"历史记录不匹配")
                check(label not in selected,"版本记录重复，请刷新")
                selected[label]=item
            if page>=int(data['pages']) or (wanted and all(v in selected for v in wanted)):
                break
            check(len(selected)>previous,"历史分页不完整")
            page+=1
        if recent:
            wanted=sorted(selected,key=lambda v:int(v[1:]),reverse=True)[:recent]
            check(wanted and wanted[0]==version(r),"历史记录与当前版本不一致，请刷新")
        check(all(v in selected and selected[v].get("docRfs") for v in wanted),"指定版本不存在或缺少存储记录")
        verify()
        base=Path(destination) if destination else store.downloads()/'历史版本'
        check(base.is_absolute(),"请提供绝对目录")
        base.mkdir(parents=True,exist_ok=True)
        folder=tempfile.mkdtemp(dir=base,prefix="versions-")
        def download(label):
            try:
                verify()
                item=selected[label]
                out=a.download(r,folder,item)
                return dict(version=label,**pick(out,"file","bytes"),**pick(item,"userName","updateTime","docDescript"))
            except Exception as exc:
                return dict(version=label,error=str(exc) if isinstance(exc,(ValueError,RuntimeError)) else type(exc).__name__)
        with ThreadPoolExecutor(max_workers=3) as pool:
            results=list(pool.map(download,wanted))
        verify()
        done=sum("file" in row for row in results)
        return dict(view="download-set",environment="生产环境",logged_in=True,directory=folder,
                    total=len(results),completed=done,requested=recent or len(wanted),items=results,
                    status="complete" if done==len(results) else "partial" if done else "failed")
    finally:
        a.client.close()
