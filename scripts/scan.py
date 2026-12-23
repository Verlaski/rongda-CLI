"""One-shot loopback login for Rongda CLI. Only the Python process handles the web session."""
import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser

import auth
import httpx
import platform_store as store
import qrcode

IDLE_SECONDS = 300
TERMINAL = {'changed','done','failed'}


class Login:
    def __init__(self, expected):
        self.expected = expected
        self.secret = secrets.token_urlsafe(32)
        self.key = None
        self.state = 'new'
        self.lock = threading.Lock()
        self.client = httpx.Client(timeout=12)
        self.last_seen = time.monotonic()
        self.last_poll = 0
        self.saved_generation = None
        self.finished = None

    def handle(self, action):
        with self.lock:
            self.last_seen = time.monotonic()
            if self.state not in TERMINAL:
                if auth.generation() != self.expected:
                    self.state = 'changed'
                elif self.key is None or (action=='refresh' and self.state=='expired'):
                    self.key = secrets.token_urlsafe(16)[:21]
                    self.state = 'waiting'
                    self.last_poll = 0
                elif action=='poll' and self.state!='expired' and self.last_seen-self.last_poll>=1:
                    self.last_poll = self.last_seen
                    self.poll()
            if self.state in TERMINAL:
                self.finished = self.finished or time.monotonic()
                self.key = None
            data = {'state':self.state}
            if action in ('start','refresh') and self.state in ('waiting','offline'):
                qr = qrcode.QRCode(box_size=6,border=4)
                qr.add_data('http://rongdasoft.com/?uuid='+self.key+'&type=rongdasoft&loginType=web')
                buf = BytesIO()
                qr.make_image(fill_color='#102443',back_color='white').save(buf,format='PNG')
                data['image'] = 'data:image/png;base64,'+base64.b64encode(buf.getvalue()).decode('ascii')
            return data

    def poll(self):
        try:
            result = auth.poll(self.key, client=self.client)
            status = result['loginQRCode']
        except httpx.HTTPError:
            self.state = 'offline'
            return
        except (ValueError,KeyError,TypeError):
            self.state = 'expired'
            return
        if status.get('expired') or status.get('status')==3:
            self.state = 'expired'
        elif status.get('status')==2:
            try:
                self.saved_generation = auth.save(auth.session(result),self.expected)
                self.state = 'done'
            except Exception:
                self.state = 'changed' if auth.generation()!=self.expected else 'failed'
        else:
            self.state = 'scanned' if status.get('status')==1 else 'waiting'

    def active(self):
        now = time.monotonic()
        if self.finished is not None:
            return now-self.finished < 4
        return now-self.last_seen < IDLE_SECONDS


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        return

    def setup(self):
        super().setup()
        self.connection.settimeout(5)

    def send(self, data, mime):
        self.send_response(200)
        self.send_header('Content-Type',mime+'; charset=utf-8')
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        try:
            self.wfile.write(data)
        except ConnectionError:
            pass

    def do_GET(self):
        if self.path!='/' or self.headers.get('Host')!=self.server.host:
            return self.send_error(404)
        self.send(self.server.page,'text/html')

    def do_POST(self):
        if (self.path not in ('/start','/poll','/refresh') or
            self.headers.get('Host')!=self.server.host or
            self.headers.get('Origin')!=self.server.origin or
            not secrets.compare_digest(self.headers.get('X-Login','').encode(),self.server.login.secret.encode())):
            return self.send_error(403)
        result = self.server.login.handle(self.path[1:])
        self.send(json.dumps(result).encode(),'application/json')


def serve(ready, expected):
    with ThreadingHTTPServer(('127.0.0.1',0),Handler) as server:
        server.host = '127.0.0.1:'+str(server.server_port)
        server.origin = 'http://'+server.host
        server.page = Path(__file__).with_name('login.html').read_bytes()
        server.login = Login(expected)
        server.timeout = 1
        try:
            if not webbrowser.open(server.origin+'/#'+server.login.secret,new=2):
                raise RuntimeError('未找到可用的默认浏览器')
            ready()
            while server.login.active():
                server.handle_request()
                if server.login.saved_generation:
                    import catalog
                    threading.Thread(target=catalog.prefetch, args=(server.login.saved_generation,),
                                     daemon=False).start()
                    server.login.saved_generation = None
        finally:
            server.login.client.close()


def launch():
    opts = dict(stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    if store.WINDOWS:
        opts['creationflags'] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        opts['start_new_session'] = True
    with tempfile.TemporaryDirectory(prefix='rongda-qr-') as tmp:
        flag = Path(tmp)/'ready'
        p = subprocess.Popen([sys.executable,'-B','-X','utf8',str(Path(__file__).resolve()),
                              str(flag),auth.generation()],**opts)
        until = time.monotonic()+8
        while not flag.exists():
            if p.poll() is not None:
                raise RuntimeError('登录页启动失败，请检查默认浏览器和 doctor 的依赖结果。')
            if time.monotonic()>=until:
                return dict(status='starting',logged_in=False,
                            message='本机登录页正在启动。请扫码确认，完成后请回到 Agent 对话界面，回复“已登录”。请先结束本轮。')
            time.sleep(.08)
    return dict(status='awaiting_scan',logged_in=False,
                message='已请求默认浏览器打开荣大智慧云登录页。请用荣大智慧云 App 扫码并在手机上确认，完成后请回到 Agent 对话界面，回复“已登录”。请先结束本轮。')


if __name__=='__main__':
    flag=Path(sys.argv[1])
    def ready():
        if flag.name=='ready' and flag.parent.name.startswith('rongda-qr-'):
            try:flag.touch(exist_ok=False)
            except FileNotFoundError:pass
    serve(ready,sys.argv[2])
