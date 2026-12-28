import datetime as dt
import json
import secrets
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request,urlopen
import app

NOW=dt.datetime(2027,1,5,10,0) # Tuesday
DATE="2027-01-05"
def body(guests=2,date=DATE,time="17:00",occasion="None",key=None):
    return {"date":date,"time":time,"guests":guests,"occasion":occasion,"request_key":key or secrets.token_hex(16)}

class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=Path(self.tmp.name)/"test.sqlite"
        self.store=app.Store(self.path,lambda:NOW)
    def tearDown(self):self.tmp.cleanup()
    def test_schedule(self):
        cases={"2027-01-04":(),"2027-01-05":("17:00","18:30","20:00"),"2027-01-06":("17:00","18:30","20:00"),"2027-01-07":("17:00","18:30","20:00"),"2027-01-08":("17:00","18:30","20:00","21:30"),"2027-01-09":("17:00","18:30","20:00","21:30"),"2027-01-10":("12:00","13:30")}
        for date,slots in cases.items():
            self.assertEqual(app.SLOT_MAP[dt.date.fromisoformat(date).weekday()],slots)
    def test_initial_availability(self):
        self.assertEqual(self.store.availability(DATE)["slots"][0]["remaining"],22)
        self.assertEqual(self.store.horizon()["suggested"],DATE)
    def test_validate_date(self):
        for bad in ("2027-02-30","2027-01-04","2027-02-05","no","01/05/2027",None):
            with self.subTest(bad=bad),self.assertRaises(app.DemoError):self.store.availability(bad)
    def test_validate_party(self):
        for bad in (True,0,7,"2",2.5,[],None):
            with self.subTest(bad=bad),self.assertRaises(app.DemoError):self.store.book(body(bad))
    def test_reject_closed_and_past(self):
        with self.assertRaises(app.DemoError):self.store.book(body(date="2027-01-11"))
        late=app.Store(self.path,lambda:dt.datetime(2027,1,5,18,0))
        with self.assertRaises(app.DemoError):late.book(body(time="17:00"))
        self.assertEqual([s["time"] for s in late.availability(DATE)["slots"]],["18:30","20:00"])
    def test_reject_occasion_time_and_extra_data(self):
        for b in [body(time="17:15"),body(occasion="unknown"),body(key="bad"),{**body(),"name":"synthetic"}]:
            with self.assertRaises(app.DemoError):self.store.book(b)
    def test_booking_and_other_slots(self):
        r=self.store.book(body(6))
        self.assertEqual(r["remaining"],16);self.assertEqual(r["status"],"Booked")
        slots=self.store.availability(DATE)["slots"]
        self.assertEqual([s["remaining"] for s in slots],[16,22,22])
    def test_cancel_releases_and_repeated_cancel_conflicts(self):
        r=self.store.book(body(4))
        self.assertEqual(self.store.cancel(r["ref"])["status"],"Cancelled")
        self.assertEqual(self.store.availability(DATE)["slots"][0]["remaining"],22)
        with self.assertRaises(app.DemoError) as cm:self.store.cancel(r["ref"])
        self.assertEqual(cm.exception.status,409)
        self.assertEqual(self.store.list_day(DATE)["reservations"][0]["status"],"Cancelled")
    def test_persist_after_reopen(self):
        r=self.store.book(body(3,occasion="Birthday"))
        other=app.Store(self.path,lambda:NOW)
        self.assertEqual(other.list_day(DATE)["reservations"][0]["ref"],r["ref"])
        self.assertEqual(other.availability(DATE)["slots"][0]["remaining"],19)
    def test_request_key_idempotency(self):
        request=body(4);a=self.store.book(request);b=self.store.book(request)
        self.assertEqual(a["ref"],b["ref"]);self.assertEqual(len(self.store.list_day(DATE)["reservations"]),1)
        with self.assertRaises(app.DemoError) as cm:self.store.book({**request,"guests":5})
        self.assertEqual(cm.exception.status,409)
        self.store.cancel(a["ref"]);self.assertEqual(self.store.book(request)["status"],"Cancelled")
    def test_concurrent_same_request_key(self):
        request=body(4)
        with ThreadPoolExecutor(max_workers=4) as pool:rs=list(pool.map(lambda _:self.store.book(request),range(4)))
        self.assertEqual(len({r["ref"] for r in rs}),1)
        self.assertEqual(self.store.availability(DATE)["slots"][0]["remaining"],18)
    def test_concurrent_capacity(self):
        def book(_):
            try:return self.store.book(body(6))["status"]
            except app.DemoError as e:return e.status
        with ThreadPoolExecutor(max_workers=8) as pool:rs=list(pool.map(book,range(8)))
        self.assertEqual(rs.count("Booked"),3);self.assertEqual(rs.count(409),5)
        self.assertEqual(self.store.availability(DATE)["slots"][0]["remaining"],4)
        self.store.book(body(4))
        self.assertEqual(self.store.availability(DATE)["slots"][0]["remaining"],0)
        with self.assertRaises(app.DemoError):self.store.book(body(1))
    def test_seed_once_and_capacity(self):
        self.store.seed_demo();self.store.seed_demo()
        r=self.store.list_day("2027-01-06")
        self.assertEqual(len(r["reservations"]),3)
        self.assertEqual(r["slots"][0]["remaining"],10)

class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.store=app.Store(Path(self.tmp.name)/"test.sqlite",lambda:NOW)
        self.server=app.make_server(self.store)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.base=f"http://127.0.0.1:{self.server.server_port}"
    def tearDown(self):
        self.server.shutdown();self.server.server_close();self.thread.join();self.tmp.cleanup()
    def call(self,path,data=None,headers=None):
        req=Request(self.base+path,data=json.dumps(data).encode() if data is not None else None,headers=headers or ({"Content-Type":"application/json"} if data is not None else {}))
        try:
            with urlopen(req) as response:return response.status,response.read(),response.headers
        except HTTPError as e:return e.code,e.read(),e.headers
    def test_real_http_flow(self):
        code,data,_=self.call("/api/reservations",body(3));self.assertEqual(code,201)
        ref=json.loads(data)["ref"]
        code,data,_=self.call("/api/admin?date="+DATE);self.assertEqual(json.loads(data)["reservations"][0]["ref"],ref)
        self.assertEqual(self.call("/api/cancel",{"ref":ref})[0],200)
        code,data,_=self.call("/api/availability?date="+DATE);self.assertEqual(json.loads(data)["slots"][0]["remaining"],22)
    def test_http_server_restart_retains_record(self):
        data=json.loads(self.call("/api/reservations",body(4))[1])
        self.server.shutdown();self.server.server_close();self.thread.join()
        self.store=app.Store(self.store.path,lambda:NOW)
        self.server=app.make_server(self.store)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.base=f"http://127.0.0.1:{self.server.server_port}"
        self.assertEqual(json.loads(self.call("/api/admin?date="+DATE)[1])["reservations"][0]["ref"],data["ref"])
        self.assertEqual(json.loads(self.call("/api/availability?date="+DATE)[1])["slots"][0]["remaining"],18)
    def test_http_bad_origin_host_and_content_type(self):
        self.assertEqual(self.call("/api/reservations",body(),{"Content-Type":"application/json","Origin":"https://example.invalid"})[0],403)
        self.assertEqual(self.call("/api/config",headers={"Host":"example.invalid"})[0],403)
        self.assertEqual(self.call("/api/reservations",body(),{"Content-Type":"text/plain"})[0],415)
    def test_static_allowlist_and_security_headers(self):
        code,data,headers=self.call("/")
        self.assertEqual(code,200);self.assertIn(b"Saffron",data);self.assertIn("frame-ancestors 'none'",headers["Content-Security-Policy"])
        self.assertEqual(self.call("/app.py")[0],404)

if __name__=="__main__":unittest.main()
