"""Shared account operations for Rongda's web session. Never expose raw responses."""
from contextlib import closing
import sqlite3

import httpx
import platform_store as store
import auth
from rdapi import API, pick

ORG_PATH = "/global/org/v420/getOrgInfosByCrmId"
PROFILE_PATH = "/sys/v350/userInfo"
LOGOUT_PATH = "/global/loginOut"
EXPIRED = {"-462"}


def logged_out(status, message, **extra):
    return dict(view="account", environment="生产环境", logged_in=False,
                status=status, message=message, **extra)


def current():
    try:
        return API()
    except auth.NotLoggedIn:
        return None


def profile(api):
    raw = api.post(PROFILE_PATH)
    if not isinstance(raw, dict) or not raw.get("crmId"):
        raise ValueError("未能核实登录身份，请检查会话")
    if api.h["crmId"] not in ("0", str(raw["crmId"])):
        raise ValueError("登录身份不一致，请重新查询")
    # The upstream response includes private fields. Return only a display-safe subset.
    account = str(raw.get("username") or raw.get("mobile") or raw.get("telephone") or "")
    return dict(name=raw.get("name") or "未提供姓名", crm_id=str(raw["crmId"]),
                account=(account[:3]+"****"+account[-4:] if len(account)>=10
                         else account[:1]+"***" if account else None))


def whoami():
    api = current()
    if api is None:
        return logged_out("not_logged_in", "尚未登录，请使用 login 扫码。")
    try:
        user = profile(api)
        orgs = [pick(o,"id","orgName","orgNameNote") for o in api.post(ORG_PATH)]
    except ValueError as exc:
        if any(str(exc).startswith(f"{p} 返回 {code} ") for p in (PROFILE_PATH,ORG_PATH) for code in EXPIRED):
            return logged_out("expired", "服务器提示会话失效，请重新扫码。")
        raise
    finally:
        api.client.close()
    return dict(view="account", environment="生产环境", logged_in=True,
                status="authenticated", user=user, organizations=orgs, total=len(orgs))


def invalidate():
    import control
    auth.rotate_generation()
    with control.mutex:
        control.pending.clear()
    if store.MAC:
        store.delete_secret(store.REVIEW)
        store.delete_secret(store.REVIEW + "/operations/cli")
        return
    dbfile = store.review_dir()/"review.db"
    if dbfile.is_file():
        with closing(sqlite3.connect(dbfile)) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='operations'").fetchone():
                db.execute("DELETE FROM operations")
                db.commit()
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='review'").fetchone():
                db.execute("DELETE FROM review")
                db.commit()


def logout():
    """Do not turn transport errors or arbitrary business failures into local logout."""
    api = current()
    if api is None:
        with auth.session_lock():invalidate()
        return logged_out("not_logged_in","本机没有登录会话，未发送退出请求。",remote_confirmed=False)
    try:
        try:
            response = api.client.post(auth.BASE+LOGOUT_PATH,headers=api.h,
                                       json={"loginType":"web","data":None},timeout=30)
            response.raise_for_status()
            result = response.json()
            code = str(result.get("code"))
        except (httpx.HTTPError, ValueError, AttributeError) as exc:
            raise RuntimeError("服务器退出结果未知，本地凭据已保留。请先用 whoami 核实。") from exc
        expired = code in EXPIRED
        if not expired and (code!="0" or result.get("data") is False):
            raise RuntimeError("荣大服务器未确认退出，本地凭据已保留。请用 whoami 核实。")
        # A second process may have completed a fresh scan while this request was in flight.
        with auth.session_lock():
            try:
                latest=auth.load()
            except auth.NotLoggedIn:
                latest=None
            if latest and latest["token"]!=api.h["token"]:
                raise RuntimeError("退出期间账号已切换，未清除新登录。请用 whoami 核实。")
            try:
                invalidate()
                if latest and not auth.external_login():
                    store.delete_secret(auth.TARGET)
            except Exception as exc:
                raise RuntimeError("原会话已注销或失效，但本机清理未完成，请核对登录和预检状态。") from exc
        msg = "服务器确认原会话已经失效。" if expired else "荣大服务器已确认退出。"
        if auth.external_login():
            msg+="本次使用环境变量凭据，请移除原环境变量并重启服务。"
        else:
            msg+="已清除本机共享登录和待确认的上传。"
        return logged_out("expired" if expired else "logged_out",msg,
                          remote_confirmed=not expired,server_code=code)
    finally:
        api.client.close()


def switch_account():
    if auth.external_login():
        raise ValueError("当前使用环境变量登录，请先退出并移除原环境变量，再使用扫码登录。")
    previous=logout()
    return dict(view="login",environment="生产环境",logged_in=False,
                status="awaiting_scan",previous_status=previous["status"],
                message=previous["message"]+" 请用新账号扫码登录。")
