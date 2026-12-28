"""Hosted regression tests use the actual public-mode handler on loopback.
No real data, hosting service, or browser login required."""
import http.client
import json
from pathlib import Path
import secrets
import sys
import tempfile
import threading
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from hosted_app import BoundedServer, HostedHandler, IDLE_TTL

class HostedTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.server=BoundedServer(("127.0.0.1",0),HostedHandler,host="demo.example",secure=True,base=self.tmp.name)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
    def tearDown(self):
        self.server.shutdown();self.server.server_close();self.thread.join();self.tmp.cleanup()
    def req(self,path,method="GET",cookie=None,csrf=None,body=None,origin="https://demo.example",host="demo.example",raw=None):
        headers={"Host":host}
        if cookie:headers["Cookie"]=cookie
        if csrf:headers["X-Demo-CSRF"]=csrf
        if method=="POST":
            if origin is not None:headers["Origin"]=origin
            headers["Content-Type"]="application/json"
            raw=raw if raw is not None else json.dumps(body).encode()
        c=http.client.HTTPConnection("127.0.0.1",self.server.server_port,timeout=5)
        c.request(method,path,body=raw,headers=headers)
        r=c.getresponse();payload=json.loads(r.read());h=dict(r.getheaders());status=r.status;c.close()
        return status,payload,h
    def config(self):
        status,data,h=self.req("/api/config");self.assertEqual(status,200)
        cookie=h["Set-Cookie"];self.assertIn("HttpOnly",cookie);self.assertIn("Secure",cookie);self.assertIn("SameSite=Strict",cookie)
        return cookie.split(";")[0],data["csrf"],data["suggested"]
    def book(self,cookie,csrf,day,slot,key=None,guests=2,**extra):
        return self.req("/api/reservations","POST",cookie,csrf,{"date":day,"time":slot,"guests":guests,"occasion":"None","request_key":key or secrets.token_hex(16),**extra})
    def test_isolation_idempotency_capacity_cancel_reset(self):
        a,ca,day=self.config();b,cb,_=self.config();self.assertNotEqual(a,b);self.assertNotEqual(ca,cb)
        slot=self.req("/api/availability?date="+day,cookie=a)[1]["slots"][0]["time"]
        available=self.req("/api/availability?date="+day,cookie=a)[1]["slots"][0]["remaining"]
        key=secrets.token_hex(16);status,res,_=self.book(a,ca,day,slot,key);self.assertEqual(status,201)
        self.assertEqual(self.book(a,ca,day,slot,key)[1]["ref"],res["ref"])
        self.assertEqual(self.req("/api/availability?date="+day,cookie=a)[1]["slots"][0]["remaining"],available-2)
        self.assertEqual(self.req("/api/availability?date="+day,cookie=b)[1]["slots"][0]["remaining"],available)
        self.assertNotIn(res["ref"],[r["ref"] for r in self.req("/api/admin?date="+day,cookie=b)[1]["reservations"]])
        self.assertEqual(self.req("/api/cancel","POST",b,cb,{"ref":res["ref"]})[0],404)
        self.assertEqual(self.req("/api/cancel","POST",a,ca,{"ref":res["ref"]})[0],200)
        self.assertEqual(self.req("/api/availability?date="+day,cookie=a)[1]["slots"][0]["remaining"],available)
        self.assertEqual(self.req("/api/reset","POST",a,ca,{})[0],200)
        self.assertNotIn(res["ref"],[r["ref"] for r in self.req("/api/admin?date="+day,cookie=a)[1]["reservations"]])
        self.assertEqual(len(self.req("/api/admin?date="+day,cookie=b)[1]["reservations"]),3)
    def test_host_origin_csrf_cookie_fail_closed(self):
        a,ca,day=self.config();b,cb,_=self.config()
        self.assertEqual(self.req("/api/config",host="evil.example")[0],403)
        self.assertEqual(self.req("/health",host="probe.internal")[0],200)
        self.assertEqual(self.req("/api/admin?date="+day)[0],401)
        self.assertEqual(self.req("/api/reset","POST",a,ca,{},origin=None)[0],403)
        self.assertEqual(self.req("/api/reset","POST",a,ca,{},origin="https://evil.example")[0],403)
        self.assertEqual(self.req("/api/reset","POST",a,cb,{})[0],403)
        self.assertEqual(self.req("/api/reset","POST",a,None,{})[0],403)
        self.assertEqual(self.req("/api/reset","POST",None,ca,{})[0],401)
    def test_malformed_no_personal_data(self):
        a,ca,day=self.config()
        slot=self.req("/api/availability?date="+day,cookie=a)[1]["slots"][0]["time"]
        self.assertEqual(self.book(a,ca,day,slot,contact="not accepted")[0],400)
        self.assertEqual(self.book(a,ca,day,slot,guests=True)[0],400)
        self.assertEqual(self.req("/api/reset","POST",a,ca,raw=b'{"a":1,"a":2}')[0],400)
        self.assertEqual(self.req("/api/reset","POST",a,ca,raw=b'{"a":NaN}')[0],400)
        self.assertEqual(self.req("/api/reset","POST",a,ca,raw=b' '+b' '*2048)[0],413)
        self.assertEqual(self.req("/api/admin?date=garbage",cookie=a)[0],400)
        self.assertEqual(self.req("/api/reset","POST",a,ca,{"extra":"not accepted"})[0],400)
    def test_expiry_and_rate(self):
        a,ca,day=self.config()
        token=a.split("=",1)[1]
        s=self.server.sessions.items[token];s.last-=IDLE_TTL+1
        self.assertEqual(self.req("/api/admin?date="+day,cookie=a)[0],401)
        status,data,h=self.req("/api/config",cookie=a);self.assertEqual(status,200);self.assertNotEqual(h["Set-Cookie"].split(";")[0],a)
        fresh=h["Set-Cookie"].split(";")[0];csrf=data["csrf"]
        for _ in range(25):self.assertEqual(self.req("/api/reset","POST",fresh,csrf,{})[0],200)
        self.assertEqual(self.req("/api/reset","POST",fresh,csrf,{})[0],429)
if __name__=="__main__":unittest.main()
