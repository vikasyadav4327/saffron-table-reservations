"""Saffron Table, local fictional reservation demo. Python 3.10+ standard library."""
import argparse
import contextlib
import datetime as dt
import json
import re
import secrets
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent
CAPACITY = 22
OCCASIONS = {"None", "Birthday", "Anniversary", "Catch-up"}
SLOT_MAP = {0:(), 1:("17:00","18:30","20:00"), 2:("17:00","18:30","20:00"), 3:("17:00","18:30","20:00"), 4:("17:00","18:30","20:00","21:30"), 5:("17:00","18:30","20:00","21:30"), 6:("12:00","13:30")}

class DemoError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status

def validate_date(value, now, *, bookable=True):
    if not isinstance(value,str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",value):
        raise DemoError("Choose a valid date (YYYY-MM-DD).")
    try:
        day=dt.date.fromisoformat(value)
    except ValueError:
        raise DemoError("Choose a valid calendar date.")
    if bookable and not now.date() <= day <= now.date()+dt.timedelta(days=30):
        raise DemoError("Choose a date within the next 30 days.")
    return day

def available_times(day,now):
    slots=SLOT_MAP[day.weekday()]
    return tuple(s for s in slots if day>now.date() or (day==now.date() and dt.time.fromisoformat(s)>now.time()))

class Store:
    def __init__(self,path,clock=dt.datetime.now):
        self.path=Path(path)
        self.clock=clock
        with self.connection() as db:
            db.execute("PRAGMA journal_mode=WAL")
            with db:
                db.execute("CREATE TABLE IF NOT EXISTS reservations (ref TEXT PRIMARY KEY, day TEXT NOT NULL, slot TEXT NOT NULL, guests INTEGER NOT NULL CHECK(guests BETWEEN 1 AND 6), occasion TEXT NOT NULL CHECK(occasion IN ('None','Birthday','Anniversary','Catch-up')), status TEXT NOT NULL CHECK(status IN ('Booked','Cancelled')), created_at TEXT NOT NULL, cancelled_at TEXT)")
                db.execute("CREATE INDEX IF NOT EXISTS idx_slot ON reservations(day,slot,status)")
                db.execute("CREATE TABLE IF NOT EXISTS booking_keys (key TEXT PRIMARY KEY, ref TEXT NOT NULL UNIQUE REFERENCES reservations(ref))")
                db.execute("CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY,value TEXT NOT NULL)")
    @contextlib.contextmanager
    def connection(self):
        with contextlib.closing(sqlite3.connect(self.path,timeout=10)) as db:
            db.row_factory=sqlite3.Row
            db.execute("PRAGMA busy_timeout=10000")
            db.execute("PRAGMA foreign_keys=ON")
            yield db
    @staticmethod
    def _occupied(db,day,slot):
        return db.execute("SELECT COALESCE(SUM(guests),0) AS seats FROM reservations WHERE day=? AND slot=? AND status='Booked'",(day,slot)).fetchone()["seats"]
    def horizon(self):
        now=self.clock()
        today=now.date()
        suggested=next(today+dt.timedelta(days=n) for n in range(31) if available_times(today+dt.timedelta(days=n),now))
        return {"min":today.isoformat(),"max":(today+dt.timedelta(days=30)).isoformat(),"capacity":CAPACITY,"suggested":suggested.isoformat()}
    def availability(self,value):
        now=self.clock()
        day=validate_date(value,now)
        with self.connection() as db:
            db.execute("BEGIN")
            slots=[{"time":s,"remaining":CAPACITY-self._occupied(db,value,s),"capacity":CAPACITY} for s in available_times(day,now)]
        return {"date":value,"slots":slots}
    def book(self,body):
        if not isinstance(body,dict) or set(body)!={"date","time","guests","occasion","request_key"}:
            raise DemoError("Provide date, time, guests, occasion and request key only. No contact details.")
        value,slot,guests,occasion=(body[k] for k in ("date","time","guests","occasion"))
        key=body["request_key"]
        if not isinstance(key,str) or not re.fullmatch("[0-9a-f]{32}",key):
            raise DemoError("Invalid reservation request key.")
        if type(guests) is not int or not 1<=guests<=6:
            raise DemoError("Choose one to six guests.")
        if not isinstance(occasion,str) or occasion not in OCCASIONS:
            raise DemoError("Choose an available occasion option.")
        with self.connection() as db:
            try:
                db.execute("BEGIN IMMEDIATE")
                existing=db.execute("SELECT r.* FROM booking_keys k JOIN reservations r ON r.ref=k.ref WHERE k.key=?",(key,)).fetchone()
                if existing is not None:
                    if (existing["day"],existing["slot"],existing["guests"],existing["occasion"])!=(value,slot,guests,occasion):
                        raise DemoError("That request key is already used for a different selection.",409)
                    remaining=CAPACITY-self._occupied(db,existing["day"],existing["slot"])
                    db.commit()
                    return {"ref":existing["ref"],"date":value,"time":slot,"guests":guests,"occasion":occasion,"status":existing["status"],"remaining":remaining}
                now=self.clock()
                day=validate_date(value,now)
                if not isinstance(slot,str) or slot not in available_times(day,now):
                    raise DemoError("Choose an open, future seating time.")
                remaining=CAPACITY-self._occupied(db,value,slot)
                if guests>remaining:
                    raise DemoError(f"That seating now has {remaining} seats left. Choose another time.",409)
                ref=secrets.token_hex(6).upper()
                db.execute("INSERT INTO reservations(ref,day,slot,guests,occasion,status,created_at) VALUES(?,?,?,?,?,'Booked',?)",(ref,value,slot,guests,occasion,now.isoformat(timespec="seconds")))
                db.execute("INSERT INTO booking_keys(key,ref) VALUES(?,?)",(key,ref))
                db.commit()
            except Exception:
                db.rollback()
                raise
        return {"ref":ref,"date":value,"time":slot,"guests":guests,"occasion":occasion,"status":"Booked","remaining":remaining-guests}
    def list_day(self,value):
        now=self.clock()
        day=validate_date(value,now,bookable=False)
        with self.connection() as db:
            db.execute("BEGIN")
            rows=[dict(x) for x in db.execute("SELECT ref,day,slot,guests,occasion,status,created_at,cancelled_at FROM reservations WHERE day=? ORDER BY slot,created_at,ref",(value,))]
            slots=[{"time":s,"remaining":CAPACITY-self._occupied(db,value,s),"capacity":CAPACITY} for s in SLOT_MAP[day.weekday()]]
        return {"date":value,"reservations":rows,"slots":slots}
    def cancel(self,ref):
        if not isinstance(ref,str) or not re.fullmatch("[A-F0-9]{12}",ref):
            raise DemoError("Invalid reservation reference.")
        with self.connection() as db:
            try:
                db.execute("BEGIN IMMEDIATE")
                row=db.execute("SELECT status FROM reservations WHERE ref=?",(ref,)).fetchone()
                if row is None:
                    raise DemoError("Reservation not found.",404)
                if row["status"]=="Cancelled":
                    raise DemoError("Reservation already cancelled. Refresh the diary.",409)
                db.execute("UPDATE reservations SET status='Cancelled',cancelled_at=? WHERE ref=?",(self.clock().isoformat(timespec="seconds"),ref))
                db.commit()
            except Exception:
                db.rollback()
                raise
        return {"ref":ref,"status":"Cancelled"}
    def seed_demo(self):
        """A one-time optional, explicitly requested synthetic fixture."""
        with self.connection() as db:
            try:
                db.execute("BEGIN IMMEDIATE")
                if db.execute("SELECT 1 FROM settings WHERE name='seeded'").fetchone():
                    db.commit();return
                now=self.clock()
                day=now.date()+dt.timedelta(days=1)
                while not SLOT_MAP[day.weekday()]:
                    day+=dt.timedelta(days=1)
                day=day.isoformat()
                slot=SLOT_MAP[dt.date.fromisoformat(day).weekday()][0]
                for n,guests in enumerate((4,2,6)):
                    if self._occupied(db,day,slot)+guests<=CAPACITY:
                        db.execute("INSERT INTO reservations(ref,day,slot,guests,occasion,status,created_at) VALUES(?,?,?,?,?,'Booked',?)",(secrets.token_hex(6).upper(),day,slot,guests,"None",now.isoformat(timespec="seconds")))
                db.execute("INSERT INTO settings(name,value) VALUES('seeded',?)",(day,))
                db.commit()
            except Exception:
                db.rollback();raise

def unique_json_object(pairs):
    # Duplicate object keys are ambiguous; reject them instead of accepting the last one.
    result={}
    for key,value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON object key")
        result[key]=value
    return result

def invalid_json_constant(value):
    raise ValueError("Non-standard JSON constant")

class Handler(BaseHTTPRequestHandler):
    server_version="SaffronLocal/3"
    timeout=5  # Bound incomplete local requests; this is not a production HTTP server.
    def _safe_host(self):
        expected=f"127.0.0.1:{self.server.server_port}"
        return self.headers.get("Host")==expected
    def _headers(self,kind,size,status):
        self.send_response(status)
        self.send_header("Content-Type",kind)
        self.send_header("Content-Length",str(size))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Security-Policy","default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        self.end_headers()
    def _json(self,data,status=200):
        raw=json.dumps(data,ensure_ascii=True).encode()
        self._headers("application/json; charset=utf-8",len(raw),status)
        self.wfile.write(raw)
    def _error(self,exc):
        self._json({"error":str(exc)},exc.status)
    def _dispatch(self,method):
        if not self._safe_host():
            raise DemoError("Use the exact loopback address printed by the server.",403)
        u=urlparse(self.path)
        q=parse_qs(u.query)
        path=u.path
        store=self.server.store
        if method=="GET":
            if path=="/api/config": return self._json(store.horizon())
            if path=="/api/availability":return self._json(store.availability(q.get("date",[""])[0]))
            if path=="/api/admin":return self._json(store.list_day(q.get("date",[""])[0]))
            mapping={"/":"index.html","/admin":"admin.html","/site.css":"site.css","/main.js":"main.js","/admin.js":"admin.js","/assets/mark.svg":"assets/mark.svg","/assets/table.svg":"assets/table.svg","/assets/hero.jpg":"assets/hero.jpg"}
            if path not in mapping:raise DemoError("Not found.",404)
            f=ROOT/"static"/mapping[path]
            if not f.is_file(): raise DemoError("Not found.",404)
            mime={".html":"text/html; charset=utf-8",".css":"text/css; charset=utf-8",".js":"application/javascript; charset=utf-8",".svg":"image/svg+xml",".jpg":"image/jpeg"}[f.suffix]
            raw=f.read_bytes();self._headers(mime,len(raw),200);self.wfile.write(raw);return
        if method=="POST":
            origin=self.headers.get("Origin")
            if origin is not None and origin!=f"http://127.0.0.1:{self.server.server_port}":
                raise DemoError("Cross-origin writes are not allowed.",403)
            if self.headers.get("Content-Type","").split(";")[0].strip()!="application/json":
                raise DemoError("Use application/json.",415)
            lengths=self.headers.get_all("Content-Length",[])
            if self.headers.get("Transfer-Encoding") is not None:
                raise DemoError("Transfer encoding is not supported.")
            if not lengths:raise DemoError("Request body is missing or too large.",413)
            if len(lengths)!=1 or not re.fullmatch(r"[0-9]{1,10}",lengths[0]):
                raise DemoError("Invalid content length.")
            length=int(lengths[0])
            if not 0<length<=2048:raise DemoError("Request body is missing or too large.",413)
            try:
                raw=self.rfile.read(length)
                if len(raw)!=length:raise ValueError("Incomplete body")
                body=json.loads(raw.decode("utf-8"),object_pairs_hook=unique_json_object,parse_constant=invalid_json_constant)
            except TimeoutError:raise DemoError("Request body timed out.",408)
            except (UnicodeError,ValueError):raise DemoError("Invalid JSON.")
            if path=="/api/reservations":return self._json(store.book(body),201)
            if path=="/api/cancel":
                if not isinstance(body,dict) or set(body)!={"ref"}:raise DemoError("Provide a reservation reference.")
                return self._json(store.cancel(body["ref"]))
            raise DemoError("Not found.",404)
        raise DemoError("Method not allowed.",405)
    def do_GET(self):
        try:self._dispatch("GET")
        except DemoError as e:self._error(e)
        except sqlite3.Error:self._error(DemoError("Database temporarily unavailable. Retry.",503))
    def do_POST(self):
        try:self._dispatch("POST")
        except DemoError as e:self._error(e)
        except sqlite3.Error:self._error(DemoError("Database temporarily unavailable. Retry.",503))

def make_server(store,port=0):
    server=ThreadingHTTPServer(("127.0.0.1",port),Handler)
    server.store=store
    return server

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port",type=int,default=8777)
    ap.add_argument("--db",type=Path,default=ROOT/"saffron-demo.sqlite3")
    ap.add_argument("--seed-demo",action="store_true",help="Add three synthetic reservations once, if capacity permits.")
    args=ap.parse_args()
    with make_server(Store(args.db),args.port) as server:
        if args.seed_demo:server.store.seed_demo()
        print(f"Fictional demo, local only: http://127.0.0.1:{server.server_port}",flush=True)
        try:server.serve_forever()
        except KeyboardInterrupt:pass

if __name__=="__main__":main()
