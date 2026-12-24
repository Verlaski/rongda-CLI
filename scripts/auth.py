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
    # A random generation, never a login token. Other MCP processes reject stale proposals.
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

class MigrationConflict(ValueError):
    pass


def _stamp():
    return store.state_dir() / 'account-migrated-v1'


def _mark_migrated():
    stamp = _stamp()
    stamp.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    stamp.touch(mode=0o600)


def migrate(source=None):
    """Import a legacy login once. No old credentials are deleted or written to disk."""
    if source not in (None,"mcp","cli") or external_login():
        raise ValueError("当前无法迁移该登录")
    with session_lock():
        current=store.read_secret()
        if current is not None:
            if not _stamp().exists():
                _mark_migrated()
            if source:
                raise ValueError("已有共享登录，不能覆盖")
            return current
        if _stamp().exists():
            if source:
                raise ValueError("已完成迁移，请使用扫码登录")
            return None
        candidates={}
        for kind,(key,_) in store.LEGACY.items():
            if source and source!=kind:
                continue
            raw=store.read_secret(key)
            if raw is None:
                continue
            try:
                item=json.loads(raw)
                if not isinstance(item,dict) or not isinstance(item.get("token"),str) or not item["token"]:
                    raise ValueError()
            except ValueError:
                raise ValueError("旧登录信息不可读，请选择其他登录来源或重新扫码") from None
            candidates[kind]=item
        if source and source not in candidates:
            raise ValueError("没有对应的旧登录")
        if not candidates:
            return None
        if len(candidates)==2:
            ids={str(x.get('crmId') or 0) for x in candidates.values()}
            if len(ids)>1 or '0' in ids:
                raise MigrationConflict("旧 MCP 与 CLI 账号不同或身份不明，请用户选择登录来源，再用 whoami 的 migrate_from 或 CLI whoami --migrate-from mcp/cli。不自动选择。")
        item=next(iter(candidates.values()))
        store.write_secret(item)
        saved=store.read_secret()
        if not saved or json.loads(saved)!=item:
            raise RuntimeError("迁移回读失败，原登录已保留")
        _mark_migrated()
        return saved


def save(data,expected=None):
    with session_lock():
        if expected is not None and generation()!=expected:
            raise ValueError('登录状态已变化，请刷新二维码')
        if external_login():
            raise ValueError('当前使用环境变量登录，不能覆盖')
        rotate_generation()
        store.write_secret(data)
        _mark_migrated()
        return generation()

def load():
    value=store.read_secret()
    if value is None and not _stamp().exists():
        value=migrate()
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
