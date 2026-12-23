import os,json,secrets,threading,time
import httpx
import platform_store as store
from platform_store import session_lock, TARGET

BASE='https://ibsaas.rongdasoft.com'

class NotLoggedIn(ValueError):
    pass

def _marker():
    return store.state_dir()/'session-generation'

def generation():
    try:return _marker().read_text(encoding='ascii')
    except FileNotFoundError:return 'legacy'

def rotate_generation():
    # A random generation, never a login token. Other CLI processes reject stale proposals.
    dest=_marker()
    dest.parent.mkdir(parents=True,exist_ok=True)
    tmp=dest.with_suffix('.tmp')
    tmp.write_text(secrets.token_hex(16),encoding='ascii')
    tmp.replace(dest)
    try:
        (dest.parent/'login-projects.json').unlink(missing_ok=True)
    except OSError:
        pass  # A prior generation is never reused.

def external_login():
    return False

def save(data,expected=None):
    with session_lock():
        if expected is not None and generation()!=expected:
            raise ValueError('登录状态已变化，请刷新二维码')
        if external_login():
            raise ValueError('当前使用环境变量登录，不能覆盖')
        rotate_generation()
        store.write_secret(data)
        return generation()

def load():
    value=store.read_secret()
    if value is None:raise NotLoggedIn('请先运行 login，使用荣大 App 扫码确认')
    try:return json.loads(value)
    except ValueError as exc:raise RuntimeError('本机登录信息不可读，请检查系统凭据。') from exc

def poll(key, client=httpx):
    r=client.post(BASE+'/global/getQRCodeResult',json={'data':dict(unique=key,linkFlag=False,linkSource=0)},
        headers=dict(v='653',loginType='web',Origin=BASE,Referer=BASE+'/'),timeout=12)
    r.raise_for_status()
    j=r.json()
    if str(j.get('code'))!='0':raise ValueError('登录服务返回 '+str(j.get('code')))
    return j['data']
def session(data):
    info=data.get('info') or {}
    user=data.get('userInfo') or data.get('userinfo') or info.get('userinfo') or info.get('userInfo') or {}
    token=info.get('token') or data.get('token') or info.get('userToken')
    if not token:raise ValueError('未收到登录会话，请重新扫码')
    return dict(token=token,crmId=info.get('crmId') or user.get('crmId') or data.get('crmId') or 0,
        userId=info.get('userId') or user.get('id') or 0,orgId=info.get('orgId') or user.get('orgId') or 0)
