"""Independent repository-review regressions; only temporary synthetic SQLite."""
import datetime as dt
import http.client
import json
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import app

NOW=dt.datetime(2027,1,5,10,0)
DAY='2027-01-05'

class ReviewAPI(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.store=app.Store(Path(self.temp.name)/"test.sqlite",lambda:NOW)
        self.server=app.make_server(self.store)
        self.worker=threading.Thread(target=self.server.serve_forever,daemon=True);self.worker.start()
    def tearDown(self):
        self.server.shutdown();self.server.server_close()
        self.worker.join();self.temp.cleanup()
    def req(self,path,method='GET',body=None,headers=None):
        client=http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=6)
        try:
            client.request(method,path,body,headers or {})
            response=client.getresponse()
            content=response.read()
            return response.status,content
        finally:client.close()
    def post(self,path,body,headers=None):
        return self.req(path,'POST',body,headers or {'Content-Type':'application/json'})
    def reservation(self,k,guests=6):
        return json.dumps(dict(date=DAY,time="17:00",guests=guests,occasion="None",request_key=f"{k:032x}")).encode()
    def assert_error(self,status,raw,expected):
        self.assertEqual(status,expected)
        self.assertIn('error',json.loads(raw))
    def test_malformed_raw_json_duplicate_keys_nonstandard_constants_no_writes(self):
        for raw in [b'{',b'\xff',b'{"date":null,"date":"2027-01-05"}',b'{"x":NaN}',b'{"x":Infinity}',b'[]',b'{}']:
            with self.subTest(raw=raw):
                self.assert_error(*self.post('/api/reservations',raw),400)
        self.assertEqual(self.store.list_day(DAY)['reservations'],[])
    def test_payload_length_and_transfer_encoding(self):
        self.assert_error(*self.post('/api/reservations',b''),413)
        self.assert_error(*self.post('/api/reservations',b'x'*2049),413)
        self.assert_error(*self.post('/api/reservations',b'{}',{'Content-Type':'application/json','Content-Length':'+2'}),400)
        self.assert_error(*self.post('/api/reservations',b'{}',{'Content-Type':'application/json','Transfer-Encoding':'chunked'}),400)
        c=http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=6)
        try:
            c.putrequest('POST','/api/reservations');c.putheader('Content-Type','application/json');c.putheader('Content-Length','2');c.putheader('Content-Length','100')
            c.endheaders();c.send(b'{}');r=c.getresponse();self.assert_error(r.status,r.read(),400)
        finally:c.close()
        self.assertEqual(self.store.list_day(DAY)['reservations'],[])
    def test_admin_loopback_scope_and_origin_protection(self):
        self.assertEqual(self.server.server_address[0],'127.0.0.1')
        self.assertEqual(self.req('/api/admin?date='+DAY,headers={'Host':'not-local.invalid'})[0],403)
        booking=json.loads(self.post('/api/reservations',self.reservation(1))[1])
        self.assertEqual(self.post('/api/cancel',json.dumps({'ref':booking['ref']}).encode(),{'Content-Type':'application/json','Origin':'https://not-local.invalid'})[0],403)
        self.assertEqual(self.store.list_day(DAY)['reservations'][0]['status'],'Booked')
        self.assertEqual(self.post('/api/cancel',json.dumps({'ref':booking['ref']}).encode())[0],200)
    def test_http_concurrent_capacity_cancel_and_refill(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            results=list(pool.map(lambda k:self.post('/api/reservations',self.reservation(k)),range(8)))
        self.assertEqual([r[0] for r in results].count(201),3)
        self.assertEqual([r[0] for r in results].count(409),5)
        ref=next(json.loads(r[1])['ref'] for r in results if r[0]==201)
        self.assertEqual(self.post('/api/reservations',self.reservation(9,4))[0],201)
        self.assertEqual(self.store.availability(DAY)['slots'][0]['remaining'],0)
        self.assertEqual(self.post('/api/cancel',json.dumps({'ref':ref}).encode())[0],200)
        self.assertEqual(self.store.availability(DAY)['slots'][0]['remaining'],6)
        self.assertEqual(self.post('/api/reservations',self.reservation(10))[0],201)
        self.assertEqual(self.store.availability(DAY)['slots'][0]['remaining'],0)
        self.assertEqual(self.post('/api/cancel',json.dumps({'ref':ref}).encode())[0],409)
        self.assertEqual(self.store.availability(DAY)['slots'][0]['remaining'],0)
    def test_same_key_retry_over_http_is_atomic(self):
        raw=self.reservation(1,4)
        with ThreadPoolExecutor(max_workers=5) as pool:
            results=list(pool.map(lambda _:self.post('/api/reservations',raw),range(5)))
        self.assertTrue(all(r[0]==201 for r in results))
        self.assertEqual(len({json.loads(r[1])['ref'] for r in results}),1)
        self.assertEqual(self.store.availability(DAY)['slots'][0]['remaining'],18)
        self.assertEqual(len(self.store.list_day(DAY)['reservations']),1)
