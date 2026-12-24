"""Local OS adapters shared by the MCP server and CLI."""
import json, hashlib, threading
import os
import sys
from contextlib import contextmanager
from pathlib import Path

MAC = sys.platform == 'darwin'
WINDOWS = sys.platform == 'win32'
TARGET = 'Rongda/web'
USER = 'rongda'
LEGACY = {'mcp': ('RongdaMCP/web', 'rongda-mcp'), 'cli': ('RongdaCLI/web', 'rongda-cli')}
# Old macOS items were keyed by both service and account.
def account_key(service):
    return next((user for key,user in LEGACY.values() if key == service), USER)


def review_scope():
    location = os.path.normcase(str(Path(__file__).resolve().parent))
    scope = os.environ.get("RONGDA_REVIEW_SCOPE","")
    return hashlib.sha256((location+"|"+scope).encode()).hexdigest()[:24]


REVIEW = 'Rongda/pending-review/' + review_scope()


def review_dir():
    return state_dir() / 'reviews' / review_scope()


def state_dir():
    if MAC:
        return Path.home() / 'Library' / 'Application Support' / 'Rongda'
    if WINDOWS:
        return Path(os.environ['LOCALAPPDATA']) / 'Rongda'
    raise RuntimeError('当前支持 Windows 和 macOS 本地桌面。')


def downloads():
    if MAC:
        return Path.home() / 'Downloads' / '荣大智慧云'
    from win32com.shell import shell
    import pywintypes
    folder = pywintypes.IID('{374DE290-123F-4565-9164-39C4925E467B}')
    return Path(shell.SHGetKnownFolderPath(folder, 0, None)) / '荣大智慧云'


def curl():
    return Path('/usr/bin/curl') if MAC else Path(os.environ['SystemRoot'])/'System32'/'curl.exe'


def place_download(temp, out):
    if MAC:
        # POSIX rename would silently replace a file created after the initial check.
        os.link(temp, out)
        temp.unlink()
    else:
        temp.rename(out)


_locked = threading.local()


@contextmanager
def session_lock():
    if getattr(_locked,'held',False):
        yield
        return
    with _os_lock():
        _locked.held = True
        try:
            yield
        finally:
            _locked.held = False


@contextmanager
def _os_lock():
    if MAC:
        import fcntl
        folder = state_dir()
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        with (folder/'account.lock').open('a') as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(f, fcntl.LOCK_UN)
        return
    import win32event, win32api
    handle = win32event.CreateMutex(None, False, r'Local\RongdaWebAccount')
    try:
        win32event.WaitForSingleObject(handle, win32event.INFINITE)
        try:
            yield
        finally:
            win32event.ReleaseMutex(handle)
    finally:
        win32api.CloseHandle(handle)


def keychain():
    # Use Apple's native Keychain only. Do not fall back to a plaintext backend.
    from keyring.backends.macOS import Keyring
    return Keyring()


def read_secret(service=TARGET):
    if MAC:
        try:
            return keychain().get_password(service, account_key(service))
        except Exception as exc:
            raise RuntimeError('无法读取 macOS 钥匙串，请核对访问权限。') from exc
    import win32cred, pywintypes
    try:
        return win32cred.CredRead(service, 1)['CredentialBlob'].decode('utf-16-le')
    except pywintypes.error as exc:
        if exc.winerror == 1168:
            return None
        raise RuntimeError('无法读取 Windows 凭据管理器') from exc


def write_secret(data, service=TARGET):
    value = json.dumps(data, ensure_ascii=False)
    if MAC:
        try:
            keychain().set_password(service, USER, value)
        except Exception as exc:
            raise RuntimeError('无法写入 macOS 钥匙串。') from exc
        return
    import win32cred
    win32cred.CredWrite(dict(Type=1,TargetName=service,UserName=USER,CredentialBlob=value,
                            Persist=win32cred.CRED_PERSIST_LOCAL_MACHINE),0)


def delete_secret(service=TARGET):
    if MAC:
        if read_secret(service) is not None:
            keychain().delete_password(service, USER)
        return
    import win32cred
    win32cred.CredDelete(service,1)
