"""Fictional public hosted adapter for the original transactional SQLite Store.

Run normal deployment only with explicit trusted hostname via Render environment.
Loopback test mode is separate and never enables public binding.
"""
import argparse
import collections
import contextlib
import hmac
import http.cookies
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from app import Store, DemoError, unique_json_object, invalid_json_constant

COOKIE = "saffron_demo"
MAX_SESSIONS = 128
MAX_RECORDS = 100
IDLE_TTL = 30 * 60
ABS_TTL = 2 * 60 * 60
TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{43}")
HOST_RE = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?")

def limit(bucket, cap, now, message):
    while bucket and bucket[0] <= now - 60:
        bucket.popleft()
    if len(bucket) >= cap:
        raise DemoError(message, 429)
    bucket.append(now)

def seed(store):
    day=store.horizon()["suggested"]
    slot=store.availability(day)["slots"][0]["time"]
    for guests in (4, 2, 6):
        store.book({"date":day,"time":slot,"guests":guests,"occasion":"None","request_key":secrets.token_hex(16)})

class Session:
    def __init__(self, base, token, now):
        self.token=token
        self.csrf=secrets.token_urlsafe(32)
        self.created=self.last=now
        self.active=0
        self.lock=threading.RLock()
        self.reads=collections.deque()
        self.writes=collections.deque()
        self.path=base/(token+".sqlite3")
        self.store=Store(self.path)
        seed(self.store)

class Sessions:
    def __init__(self, base):
        self.base=Path(base).resolve()
        self.lock=threading.RLock()
        self.items={}
        self.creates=collections.deque()
    def expired(self,s,now):
        return now-s.last>=IDLE_TTL or now-s.created>=ABS_TTL
    def prune(self,now):
        for token,s in list(self.items.items()):
            if not s.active and self.expired(s,now):
                for suffix in ("","-wal","-shm"):
                    p=Path(str(s.path)+suffix)
                    assert p.parent.resolve()==self.base
                    p.unlink(missing_ok=True)
                del self.items[token]
    @contextlib.contextmanager
    def lease(self,token,allow_create):
        with self.lock:
            now=time.monotonic();self.prune(now)
            s=self.items.get(token)
            if s and self.expired(s,now):s=None
            created=False
            if s is None:
                if not allow_create:raise DemoError("Demo session expired. Reload the page to start a fresh diary.",401)
                limit(self.creates,30,now,"Too many new demo sessions. Try in one minute.")
                if len(self.items)>=MAX_SESSIONS:raise DemoError("Demo capacity is busy. Try again shortly.",503)
                token=secrets.token_urlsafe(32)
                try:
                    s=Session(self.base,token,now)
                except Exception:
                    for suffix in ('','-wal','-shm'):
                        candidate=self.base/(token+'.sqlite3'+suffix)
                        assert candidate.parent.resolve()==self.base
                        candidate.unlink(missing_ok=True)
                    raise
                self.items[token]=s
                created=True
            s.active+=1
        try:
            with s.lock:
                now=time.monotonic()
                if self.expired(s,now):raise DemoError("Demo session expired. Reload the page.",401)
                limit(s.reads,100,now,"Demo request limit reached; try again in one minute.")
                s.last=now
                yield s,created
        finally:
            with self.lock:s.active-=1
    def reset(self,s):
        # Only current session, transaction; old references cannot affect other diaries.
        with s.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                db.execute("DELETE FROM booking_keys")
                db.execute("DELETE FROM reservations")
                db.execute("DELETE FROM settings")
                db.commit()
            except Exception:
                db.rollback();raise
        seed(s.store)

class BoundedServer(ThreadingHTTPServer):
    daemon_threads=True
    request_queue_size=32
    def __init__(self,address,handler,*,host=None,secure=True,base):
        self.slots=threading.BoundedSemaphore(32)
        self.sessions=Sessions(base)
        self.secure=secure
        self.host=host
        super().__init__(address,handler)
        if not secure:self.host=f"127.0.0.1:{self.server_port}"
        self.origin=("https://" if secure else "http://")+self.host
    def process_request(self,request,address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:super().process_request(request,address)
        except Exception:
            self.slots.release();raise
    def process_request_thread(self,request,address):
        try:super().process_request_thread(request,address)
        finally:self.slots.release()
    def handle_error(self,request,address):
        # No raw request content, cookie values, IPs or traceback in logs.
        print("Demo request interrupted.",flush=True)

class HostedHandler(BaseHTTPRequestHandler):
    server_version="SaffronDemo/1"
    sys_version=""
    timeout=5
    def log_message(self,*_):pass
    def _header(self,status,kind,length,cookie=None):
        self.send_response(status)
        self.send_header("Content-Type",kind)
        self.send_header("Content-Length",str(length))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("X-Robots-Tag","noindex, nofollow, noarchive")
        self.send_header("Content-Security-Policy","default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'; form-action 'self'")
        if self.server.secure:self.send_header("Strict-Transport-Security","max-age=86400")
        if cookie:
            value=f"{COOKIE}={cookie}; Path=/; HttpOnly; SameSite=Strict"+("; Secure" if self.server.secure else "")
            # No Max-Age means session cookie; server expiry is independent.
            self.send_header("Set-Cookie",value)
        self.end_headers()
    def _json(self,payload,status=200,cookie=None):
        raw=json.dumps(payload,ensure_ascii=True).encode("utf-8")
        self._header(status,"application/json; charset=utf-8",len(raw),cookie)
        self.wfile.write(raw)
    def _token(self):
        if len(self.headers.get_all("Cookie",[]))!=1:return None
        value=self.headers.get("Cookie","")
        if len(value)>1024:return None
        jar=http.cookies.SimpleCookie()
        try:jar.load(value)
        except http.cookies.CookieError:return None
        token=jar[COOKIE].value if COOKIE in jar else ""
        return token if TOKEN_RE.fullmatch(token) else None
    def _body(self):
        if self.headers.get("Content-Type","").split(";")[0].strip()!="application/json":
            raise DemoError("Use application/json.",415)
        lengths=self.headers.get_all("Content-Length",[])
        if self.headers.get("Transfer-Encoding") is not None or len(lengths)!=1 or not re.fullmatch("[0-9]{1,10}",lengths[0]):
            raise DemoError("Invalid content framing.",400)
        size=int(lengths[0])
        if not 0<size<=2048:raise DemoError("Request body is missing or too large.",413)
        try:
            raw=self.rfile.read(size)
            if len(raw)!=size:raise ValueError()
            return json.loads(raw.decode("utf-8"),object_pairs_hook=unique_json_object,parse_constant=invalid_json_constant)
        except (UnicodeError,ValueError) as e:raise DemoError("Invalid JSON.") from e
        except TimeoutError as e:raise DemoError("Request body timed out.",408) from e
    def _dispatch(self,method):
        # Health has no data or state; supports platform probes with an internal Host.
        if method=="GET" and self.path=="/health":return self._json({"status":"ok"})
        if self.headers.get_all("Host",[])!=[self.server.host]:
            raise DemoError("Unrecognised demo host.",403)
        if len(self.path)>512 or not self.path.startswith("/") or self.path.startswith("//"):
            raise DemoError("Invalid request path.",400)
        u=urlsplit(self.path)
        if u.netloc or u.scheme or u.fragment:raise DemoError("Invalid request path.")
        path=u.path
        if method=="GET":
            mapping={"/":"index.html","/admin":"admin.html","/site.css":"site.css","/main.js":"main.js","/admin.js":"admin.js","/assets/mark.svg":"assets/mark.svg","/assets/table.svg":"assets/table.svg","/assets/hero.jpg":"assets/hero.jpg"}
            if path in mapping:
                if u.query:raise DemoError("Unexpected static query.",400)
                f=ROOT/"static"/mapping[path]
                raw=f.read_bytes()
                kind={".html":"text/html; charset=utf-8",".css":"text/css; charset=utf-8",".js":"application/javascript; charset=utf-8",".svg":"image/svg+xml",".jpg":"image/jpeg"}[f.suffix]
                self._header(200,kind,len(raw));self.wfile.write(raw);return
            if path not in ("/api/config","/api/availability","/api/admin"):raise DemoError("Not found.",404)
            if self.headers.get('Sec-Fetch-Site')=='cross-site' or self.headers.get('Origin') not in (None,self.server.origin):
                raise DemoError('Cross-origin API requests are not allowed.',403)
            if path=='/api/config' and u.query:raise DemoError('Unexpected config query.')
            with self.server.sessions.lease(self._token(),path=='/api/config') as (s,new):
                if path=="/api/config":
                    if u.query:raise DemoError("Unexpected config query.")
                    return self._json({**s.store.horizon(),"csrf":s.csrf,"session":"fictional","idle_minutes":30},cookie=s.token if new else None)
                q=parse_qs(u.query,keep_blank_values=True,max_num_fields=2)
                if set(q)!={"date"} or len(q["date"])!=1:raise DemoError("Choose one service date.")
                day=q["date"][0]
                if path=="/api/availability":payload=s.store.availability(day)
                else:payload=s.store.list_day(day)
                return self._json(payload)
        if method=="POST":
            if path not in ("/api/reservations","/api/cancel","/api/reset") or u.query:raise DemoError("Not found.",404)
            if self.headers.get_all("Origin",[])!=[self.server.origin]:raise DemoError("Cross-origin writes are not allowed.",403)
            with self.server.sessions.lease(self._token(),False) as (s,_):
                supplied=self.headers.get_all("X-Demo-CSRF",[])
                if len(supplied)!=1 or not TOKEN_RE.fullmatch(supplied[0]) or not hmac.compare_digest(supplied[0],s.csrf):
                    raise DemoError("Invalid demo session request. Reload.",403)
                limit(s.writes,25,time.monotonic(),"Demo write limit reached; try again in one minute.")
                body=self._body()
                if path=="/api/reservations":
                    with s.store.connection() as db:
                        count=db.execute("SELECT COUNT(*) FROM reservations").fetchone()[0]
                        existing=isinstance(body,dict) and isinstance(body.get("request_key"),str) and db.execute("SELECT 1 FROM booking_keys WHERE key=?",(body["request_key"],)).fetchone()
                    if count>=MAX_RECORDS and not existing:raise DemoError("Demo diary limit reached; reset it to continue.",409)
                    return self._json(s.store.book(body),201)
                if path=="/api/cancel":
                    if not isinstance(body,dict) or set(body)!={"ref"}:raise DemoError("Provide a reservation reference only.")
                    return self._json(s.store.cancel(body["ref"]))
                if body!={}:raise DemoError("Reset accepts no data.")
                self.server.sessions.reset(s)
                return self._json({"status":"reset"})
        raise DemoError("Method not allowed.",405)
    def _handle(self,method):
        try:self._dispatch(method)
        except DemoError as e:self._json({"error":str(e)},e.status)
        except (sqlite3.Error,OSError,ValueError):self._json({"error":"Demo request unavailable. Please try again."},503)
    def do_GET(self):self._handle("GET")
    def do_POST(self):self._handle("POST")
    def do_OPTIONS(self):self._json({"error":"Method not allowed."},405)
    def do_HEAD(self):
        self._header(405,"text/plain",0)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test-loopback",action="store_true",help="Explicit isolated local test; no public binding")
    parser.add_argument("--port",type=int,default=0,help="Loopback test port; deployment reads PORT")
    args=parser.parse_args()
    if args.test_loopback:
        address=("127.0.0.1",args.port);host=None;secure=False
    else:
        host=os.environ.get("DEMO_PUBLIC_HOST") or os.environ.get("RENDER_EXTERNAL_HOSTNAME","")
        if not HOST_RE.fullmatch(host) or ".." in host or host.endswith("."):raise SystemExit("Set DEMO_PUBLIC_HOST or RENDER_EXTERNAL_HOSTNAME to the exact public hostname.")
        try:port=int(os.environ["PORT"])
        except (KeyError,ValueError):raise SystemExit("PORT is required for deployment.")
        if not 1<=port<=65535:raise SystemExit("PORT is out of range.")
        address=("0.0.0.0",port);secure=True
    with tempfile.TemporaryDirectory(prefix="saffron-fictional-") as base:
        with BoundedServer(address,HostedHandler,host=host,secure=secure,base=base) as server:
            print("Fictional demo ready on port",server.server_port,flush=True)
            server.serve_forever()

if __name__=="__main__":main()
