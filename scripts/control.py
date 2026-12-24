"""Live document state, addresses and one-use version proposals."""
import re,hashlib,secrets,threading
from dataclasses import dataclass
from pathlib import Path
import auth
from rdapi import API,check,pick,version,summary,upload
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

def context(a,parent):
    folders=[]
    seen=set()
    while parent:
        check(parent not in seen,'父目录循环')
        seen.add(parent)
        f=a.post('/doc/project/get',dict(id=parent))
        check(f['id']==parent and f['docType']==1 and str(f['projectId'])==a.h['projectId'],'父目录不匹配')
        folders.append(dict(id=parent,name=f['docName']))
        parent=f['parentId']
    project=next((p['name'] for p in a.projects() if str(p['id'])==a.h['projectId']),None)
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

def writable(a,r):
    s=live(a,r)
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


# 仅保留最近一次预检，避免换稿后误用前一份确认。编号只做关联，不代表用户同意。
pending: dict[str,Proposal]={}
mutex=threading.Lock()
def proposal(url,local_file):
    epoch=auth.generation()
    with mutex:pending.clear()
    a,r=resolve(url)
    path=Path(local_file)
    check(path.is_absolute(),'请传入本地绝对路径')
    path=path.resolve(strict=True)
    info=upload(a,r['parentId'],r['id'],r['docName'],version(r),str(path),False)
    ctx=context(a,r['parentId'])
    org=next(x['orgName'] for x in a.post('/global/org/v420/getOrgInfosByCrmId') if str(x['id'])==a.h['orgId'])
    full='/'.join([org,ctx['project']]+[x['name'] for x in ctx['folders']]+[r['docName']])
    with path.open('rb') as f:digest=hashlib.file_digest(f,'sha256').hexdigest()
    request_id=secrets.token_urlsafe(18)
    info.update(ctx,org=org,address=url,remote_path=full,from_version=version(r),
                to_version='V'+str(int(r['docVersionNumber'])+1),request_id=request_id,
                message='仅预检，未上传。请核对两端文件与版本，直接在对话中回复是否上传。')
    with mutex:
        pending.clear()
        pending[request_id]=Proposal(url,str(path),digest,ctx,a.h['crmId'],r['docId'],version(r),epoch)
    return info


def commit(request_id, user_reply, decision):
    # 语义判断由能看到真实对话的 Agent 完成。服务端只接收显式决定，不能从普通文本认证发言人。
    check(decision in ('confirm','cancel') and isinstance(user_reply,str) and user_reply.strip(),
          '请等待用户对本次预检明确表态')
    with mutex:
        item=pending.pop(request_id,None)
    check(item,'预检已替换、已使用或会话已重启，请重新预检')
    if decision=='cancel':
        return dict(status='cancelled',message='已取消本次预检，未上传。')
    # 不要求固定肯定词。宿主误标为 confirm 时，额外拦截明显的疑问、拒绝和暂缓指令。
    check(not re.search(r'[?？]|取消|先别|不要|别传|不传|不行|不可以|不同意|不确认|暂停|等等|等一下|等会|稍后|再说|换一|是否|吗[。！!\s]*$|\b(no|wait|cancel|stop)\b',user_reply,re.I),
          '回复包含疑问或保留意见，未上传。请澄清后重新预检')
    check(item.generation==auth.generation(),'登录已切换或退出，请重新预检')
    a,r=resolve(item.url)
    check(a.h['crmId']==item.account and r['docId']==item.document and
          context(a,r['parentId'])==item.context,'账号、项目、路径或文件已变化，请重新预检')
    return upload(a,r['parentId'],r['id'],r['docName'],item.previous,item.local,True,
                  approved_digest=item.digest,expected_doc_id=item.document,expected_generation=item.generation)
