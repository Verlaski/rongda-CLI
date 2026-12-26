from functools import lru_cache
import platform_store as store
from pathlib import Path
import httpx,auth,logging,tempfile
import upload_core
from urllib.parse import urlsplit,urljoin
logging.getLogger('httpx').setLevel(logging.WARNING)
logging.getLogger('httpcore').setLevel(logging.WARNING)

def check(ok,msg):
    if not ok:raise ValueError(msg)
def rows(data):
    if isinstance(data,list):return data
    if isinstance(data,dict):
        for k in ('content','list','records','rows','projectList','orgList','orgInfos','projects','data'):
            if isinstance(data.get(k),list):return data[k]
    raise ValueError('未识别列表结构')
def pick(obj,*names):
    return {k:obj[k] for k in names if k in obj}
def version(r):return 'V'+str(r['docVersionNumber']).lstrip('V')
@lru_cache(maxsize=1)
def tls_context():
    # Reuse only the trust configuration. Each account keeps its own client and cookies.
    return httpx.create_ssl_context()


class API:
    def __init__(self,org=0,project=0):
        self.client=httpx.Client(timeout=30, verify=tls_context())
        s=auth.load()
        self.h={k:str(v or 0) for k,v in s.items()}
        self.h.update(v='653',loginType='web',projectId=str(project),Origin=auth.BASE,Referer=auth.BASE+'/')
        if org:self.h.update(orgId=str(org),userId='0')
        if org or (self.h['orgId']!='0' and self.h['userId']=='0'):
            result=self.post('/sys/getUserId',dict(orgId=int(self.h['orgId'])))
            if isinstance(result,dict):result=result.get('userId') or result.get('id')
            check(result,'未解析组织用户编号')
            self.h['userId']=str(result)
    def post(self,path,data=None,params=None,**kw):
        payload=dict(data=data or {},**kw)
        for k in ('token','loginType','userId','projectId','orgId','crmId'):payload.setdefault(k,self.h[k])
        attempts=3 if path in ('/rfs/getStsUploadPath','/rfs/downloadOuterNet','/rfs/downloadOuterNetByDocId','/global/org/v420/getOrgInfosByCrmId','/sys/getUserId','/info/project/getProjectIdAndNameList','/doc/project/auditAndLockDocStatus','/doc/project/docStatus','/doc/project/query','/doc/project/get','/doc/project/v355/getDocVersionList','/doc/validateFilePermByUserId') else 1
        for attempt in range(attempts):
          try:
            resp=self.client.post(auth.BASE+path,headers=self.h,json=payload,params=params,timeout=30)
            resp.raise_for_status()
            j=resp.json()
            break
          except Exception as e:
            if attempt+1==attempts:raise RuntimeError(path+' 请求异常 '+type(e).__name__) from None
        if str(j.get('code'))!='0':
            raise ValueError(path+' 返回 '+str(j.get('code'))+' '+str(j.get('msg',''))[:120].replace(self.h['token'],'***'))
        return j.get('data')
    def projects(self):
        from locator import project_pages
        return project_pages(self.post)
    def listing(self,parent,page=0,size=300):
        data=self.post('/doc/project/query',dict(projectId=int(self.h['projectId']),parentId=parent),pageNo=page,pageSize=size)
        return rows(data),data.get('totalElements') if isinstance(data,dict) else None
    def file(self,parent,id_):
        page=0
        seen=set()
        while True:
            items,total=self.listing(parent,page)
            for r in items:
                if str(r.get('id'))==str(id_):
                    check(str(r.get('docType'))!='1' and r.get('docId'),'目标不是文件')
                    check(str(r.get('projectId',self.h['projectId']))==self.h['projectId'] and str(r.get('parentId',parent))==str(parent),'项目或目录不匹配')
                    return r
            prev=len(seen)
            seen.update(str(r.get('id')) for r in items)
            if len(seen)==prev or (total is not None and len(seen)>=int(total)) or (total is None and len(items)<300):break
            page+=1
        raise ValueError('该目录下未找到文件，请重新查询列表')
    def download(self,r,dest,history=None):
        name=r['docName']
        check(Path(name).name==name and ':' not in name and name not in ('.','..'),'文件名异常')
        if history:
            name=Path(name).stem+'_'+version(history)+Path(name).suffix
        out=Path(dest)/name
        check(out.is_absolute() and not out.exists(),'请指定绝对目录，不能覆盖本地文件')
        check(r.get('hasDownBtn') not in (False,0,'0'),'无下载权限')
        out.parent.mkdir(exist_ok=True,parents=True)
        if history:
            permission(self,r,'history_file_download')
            meta=self.post('/rfs/downloadOuterNet',dict(rfsId=history['docRfs']),params=dict(docId=r['docId'],rfsId=history['docRfs']))
        else:
            permission(self,r,'file_download')
            meta=self.post('/rfs/downloadOuterNetByDocId',dict(rfsId=r.get('rfsId')),params=dict(docId=r['docId'],orgId=self.h['orgId']))
        url=urljoin(auth.BASE,meta['url'])
        check(urlsplit(url).scheme=='https','未返回 HTTPS 下载地址')
        self.post('/doc/project/log/addDownload',dict(projectId=int(self.h['projectId']),docName=name,id=r['id']),sourceName='项目文档',projectName=r.get('projectName',''))
        with tempfile.NamedTemporaryFile(dir=out.parent,delete=False) as tmp:
            temp=Path(tmp.name)
        try:
            import subprocess
            check(not any(c in url for c in ('"',chr(92),chr(13),chr(10))),'下载地址无效')
            curl=store.curl()
            for attempt in range(3):
                transport=[[],['--tls-max','1.2'],['--tls-max','1.2','-4']][attempt]
                result=subprocess.run([str(curl),'-q',*transport,'-fsS','--http1.1','--proto','=https','--location',
                    '--connect-timeout','30','--speed-time','90','--speed-limit','1','--output',str(temp),'--config','-'],
                    input=('url = "'+url+'"'+chr(10)).encode(),capture_output=True,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
                if result.returncode==0:break
                if result.returncode not in (18,28,35,52,55,56):break
            check(result.returncode==0,'下载失败，curl 错误码 '+str(result.returncode))
            size=temp.stat().st_size
            expected=(history or r).get('docSize')
            check(size==int(expected) if expected not in (None,'') else size>0,'下载大小不符')
            store.place_download(temp,out)
            return dict(file=str(out),bytes=size,source=summary(history or r))
        except httpx.HTTPError as e:raise RuntimeError('文件下载失败 '+type(e).__name__) from None
        finally:temp.unlink(missing_ok=True)
def summary(r):
    return {k:v for k,v in pick(r,'id','docId','parentId','projId','projectId','createUserName','userName','docDescript','docName','docSize','docType','docVersionNumber','updateUserName','updateTime','lockState','hasDownBtn','hasUploadBtn').items() if v is not None}

def permission(a,r,key):
    ok=a.post('/doc/validateFilePermByUserId',dict(ids=str(r['id']),key=key,docSource=0))
    check(ok is True,'未确认权限 '+key)

class UploadBlocked(ValueError):
    def __init__(self, reason, message, **details):
        super().__init__(message)
        self.details = dict(status="blocked", can_upload=False, reason=reason,
                            message=message, **details)


OPERATION_LOG_LIMIT = 50
OPERATION_LOG_PATTERN = r"^[\u0000-\uFFFF]*$"


def operation_log(remark, *, new=False):
    import re
    check(isinstance(remark,str), "操作日志需为文本")
    text = " ".join(remark.split())
    text = re.sub(r"^(?:【Rongda[- ](?:CLI|MCP)】\s*)+", "", text, flags=re.I)
    units = len(text.encode("utf-16-le", errors="surrogatepass")) // 2
    check(units <= OPERATION_LOG_LIMIT,
          f"操作日志超过 {OPERATION_LOG_LIMIT} 字（当前 {units}，部分表情计 2 字），请精简后重新预检")
    check(all(ord(c) <= 65535 and not 0xD800 <= ord(c) <= 0xDFFF for c in text),
          "操作日志含荣大可能拒绝的扩展字符，请改用普通文字和标点，勿用表情")
    return text or ("新增文件" if new else "上传修订稿")


def stage(a,path,source):
    import crcmod
    crc = crcmod.Crc(0x142F0E1EBA9EA3693, initCrc=0, rev=True, xorOut=0xffffffffffffffff)
    from qcloud_cos import CosConfig,CosS3Client
    logging.getLogger('qcloud_cos').setLevel(logging.CRITICAL)
    try:
        response=a.client.post(auth.BASE+'/rfs/cos/uploadOuterNetSts',headers=a.h,json={'token':a.h['token']},timeout=30)
        m=response.json()
        check(m.get('code')==0,'未获取荣大 COS 授权')
        m=m['data']
        domain=m['uploadDomain']
        check(domain.endswith(('.myqcloud.com','.rongdasoft.com')),'未知上传域名')
        key=a.post('/rfs/getStsUploadPath',params={'fileType':path.suffix[1:].lower(),'token':a.h['token']})['path']
        cfg=CosConfig(Region=m['region'],SecretId=m['accessKeyId'],SecretKey=m['accessKeySecret'],Token=m['securityToken'],Scheme='https',Domain=domain,Timeout=60)
        client=CosS3Client(cfg)
        ref=dict(Bucket=m['bucketName'],Key=key)
        uid=client.create_multipart_upload(**ref)['UploadId']
        try:
            parts=[]
            while block:=source.read(10*1024*1024):
                crc.update(block)
                n=len(parts)+1
                item=client.upload_part(**ref,UploadId=uid,PartNumber=n,Body=block,EnableMD5=True)
                parts.append(dict(PartNumber=n,ETag=item['ETag']))
            completed=client.complete_multipart_upload(**ref,UploadId=uid,MultipartUpload={'Part':parts})
        except Exception:
            try:client.abort_multipart_upload(**ref,UploadId=uid)
            except Exception:pass
            raise

        remote = completed.get("x-cos-hash-crc64ecma")
        if remote is not None and str(remote) != str(crc.crcValue):
            raise UploadBlocked("CRC64_MISMATCH","COS 完整文件 CRC64 不匹配，未登记荣大版本")
        return key, "verified" if remote is not None else "unavailable"
    except UploadBlocked:
        raise
    except Exception as e:
        import re
        issues=re.findall('SSLError|RemoteDisconnected|ConnectionError|Timeout|ConnectionResetError|TypeError|OSError|ProxyError|CERTIFICATE_VERIFY_FAILED|SSLV3_ALERT_BAD_RECORD_MAC|ReadError|ValueError|InvalidArgument',str(e))
        raise RuntimeError(str(issues)+' COS 上传未完成 '+type(e).__name__+' '+str(getattr(e,'get_error_code',lambda:'' )())) from None


def upload(a,parent,file_id,expected_name,expected_version,local_file,commit,
           approved_digest=None,expected_doc_id=None,expected_generation=None,remark="",
           *, row=None, project_name=None, expected_ref=None):
    from control import live, writable
    remark=operation_log(remark)
    p=Path(local_file)
    check(p.is_absolute() and p.is_file() and p.stat().st_size,'本地文件无效')
    check(p.suffix and p.suffix.lower()==Path(expected_name).suffix.lower(),'扩展名不匹配')
    r=row if row is not None else a.file(parent,file_id)
    if commit:
        check(expected_doc_id and r['docId']==expected_doc_id,'目标文档已变化，请重新预检')
    base=upload_core.FileIdentity(int(a.h['projectId']),parent,file_id,r['docId'],
                                  expected_name,expected_version,
                                  expected_ref if expected_ref is not None else r.get('rfsId'),
                                  r.get('docSize'),int(a.h['orgId']))
    check(base.same_file(r),"文件身份或目录不匹配")
    state = live(a,r)
    detail = dict(expected_version=expected_version,current_version=version(r),
                  version_conflict=version(r)!=expected_version,state=state)
    if detail["version_conflict"]:
        raise UploadBlocked("VERSION_CONFLICT","版本已变化，当前 "+version(r),**detail)
    if r['docName']!=expected_name:
        raise UploadBlocked("RENAMED","文件名已变化",**detail)
    if state.get("state")!="未锁定" or r.get("lockState") not in (None,-1):
        raise UploadBlocked("LOCKED" if state.get("lockState") else "LOCK_UNKNOWN",
                            "禁止上传，"+state["state"]+" "+str(state.get("userName") or ""),**detail)
    check(base.matches(r),"文件身份或存储版本已变化，请重新预检")
    origin=upload_core.guard_upload(a,r,p)
    permission(a,r,'file_upload')
    project=project_name or next((x['name'] for x in a.projects() if str(x['id'])==a.h['projectId']),None)
    check(project,'项目不在可用列表内')
    def guard(checked=None):
        if commit:check(auth.generation()==expected_generation,'登录状态已变化，请重新预检')
        if origin is not None:origin.recheck(a,r,p)
        writable(a,r,checked)
        now=a.post('/doc/project/get',dict(id=file_id))
        check(base.matches(now,detail=True) and now.get('lockState') in (None,-1),'远端已变化，停止提交')
    guard(state)
    info=dict(remark=remark,project=project,org_id=a.h['orgId'],target=summary(r),local_file=str(p),bytes=p.stat().st_size)
    if not commit:return dict(status='preview',can_upload=True,**detail,**info)
    with upload_core.snapshot(p,approved_digest,info['bytes']) as (snapshot,_,md5):
        guard()
        for attempt in range(3):
            try:
                snapshot.seek(0)
                key,info['crc64']=stage(a,p,snapshot)
                break
            except RuntimeError as e:
                if attempt==2 or not any(x in str(e) for x in ('SSLError','RemoteDisconnected','ConnectionError','Timeout','ReadError')):raise
                guard()
    guard()
    uid=int(a.h['userId'])
    common=dict(docDescript=remark,docName=r['docName'],docSize=info['bytes'],projId=int(a.h['projectId']),updateBy=uid,docPath=key,xbType=r.get('xbType') or 0)
    try:
        doc=a.post('/doc/insert',dict(**common,parentId=parent,docSource=0,createBy=uid,validateName=False,docHashcode=md5))
        check(doc.get('rfsId'),'未返回文件存储编号')
        guard()
        if origin is not None:
            origin.submitting(doc['rfsId'],info['bytes'],approved_digest)
        result=a.post('/doc/project/addDocVersion',dict(**common,id=file_id,docId=r['docId'],docRfs=doc['rfsId']),sourceName='项目文档',projectName=project)
        check(result is not False,'未确认新版，禁止自动重传')
        current=a.file(parent,file_id)
        ok=base.next_version(doc['rfsId'],info['bytes']).matches(current)
        if ok and origin is not None:
            info.update(origin.published(current,approved_digest))
        if not ok:
            info['message']='回读未能核实目标文件、版本、存储编号或大小，请查版本历史，禁止自动重试。'
        return dict(status='verified' if ok else 'unverified',current=summary(current),**info)
    except Exception as e:
        return dict(status='unverified',message='已上传存储，需查版本历史，禁止自动重试。'+(str(e) if isinstance(e,(RuntimeError,ValueError)) else type(e).__name__),**info)
