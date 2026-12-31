import json
import tempfile
import threading
import unittest
from pathlib import Path
from http.client import HTTPConnection
from drawio_live.hub import Canvas, Handler, LocalServer

class WebTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.opts = dict(host="myhost.example.ts.net",scheme="http",port=41875,login="owner@example.invalid")
        (self.home/"settings.json").write_text(json.dumps(dict(tailnet=self.opts)),encoding="utf8",newline="\n")
        self.store = Canvas(self.home,41874)

    def test_proxy(self):
        srv = LocalServer(("127.0.0.1",0),Handler)
        srv.canvas = self.store
        srv.guest = True
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        host = self.opts["host"]
        def request(method="GET",route="/",origin="http://"+host,login=self.opts["login"],
                    action="poll",proto="http",forwarded=host,**other):
            conn=HTTPConnection("127.0.0.1",srv.server_port,timeout=3)
            headers={"Tailscale-User-Login":login,"X-Forwarded-Host":forwarded,"X-Forwarded-Proto":proto,
                     "X-Canvas":"1","Origin":origin,"Content-Type":"application/json",**other}
            if not proto:
                del headers["X-Forwarded-Proto"]
            try:
                payload=json.dumps(dict(action=action))
                conn.request(method,route,body=payload if method=="POST" else None,headers=headers)
                r=conn.getresponse()
                r.read()
                return r.status
            finally:
                conn.close()
        self.assertEqual(request(),200)
        self.assertEqual(request(proto=None),200)
        self.assertEqual(request(route="/identity"),404)
        self.assertEqual(request(login="other@example.invalid"),403)
        self.assertEqual(request(forwarded="attacker.example.invalid"),403)
        self.assertEqual(request(**{"Tailscale-Funnel-Request":"?1"}),403)
        self.assertEqual(request("POST","/api",origin="https://wrong.example.invalid"),403)
        self.assertEqual(request("POST","/api",action="restore"),400)
        self.assertEqual(request("POST","/api",action="open"),400)
        self.assertEqual(request("POST","/native",action="read"),403)
        self.assertEqual(request("POST","/api",action="poll"),200)
        self.store.tailnet["scheme"]="https"
        self.assertEqual(request(),403)
        self.assertEqual(request(proto=None),403)
        self.assertEqual(request("POST","/api",proto="https",origin="https://"+host),200)
