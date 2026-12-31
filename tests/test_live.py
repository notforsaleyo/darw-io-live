import asyncio
import base64
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from urllib.parse import quote
import zlib

from mcp import Client, StdioServerParameters
from drawio_live.__main__ import Bridge, make_server
from drawio_live.model import BLANK, change, parse, summary
from drawio_live.hub import Canvas, Conflict, identity


class ModelTests(unittest.TestCase):
    def test_cold_start_timeout(self):
        from unittest.mock import patch
        bridge = Bridge(Path("."), 45368)
        with patch.object(bridge, "request", side_effect=[TimeoutError(), {"id":identity(bridge.home)}]), patch("subprocess.Popen") as spawn:
            bridge.ensure()
            spawn.assert_called_once()

    def test_xml(self):
        raw = BLANK[BLANK.index("<mxGraphModel"):BLANK.index("</diagram>")]
        z = zlib.compressobj(wbits=-15)
        encoded = base64.b64encode(z.compress(quote(raw).encode())+z.flush()).decode()
        self.assertEqual(summary(parse(BLANK.replace(raw, encoded))), summary(parse(BLANK)))
        for bad in ("<a/>", "<!DOCTYPE a>"+BLANK, BLANK.replace('id="1"', 'id="0"')):
            with self.assertRaises(ValueError):
                parse(bad)

    def test_update_keeps_other_pages_and_custom_fields(self):
        xml = BLANK.replace("</root>", '<object id="g" label="old" custom="KEEP">'
                            '<mxCell parent="1" vertex="1"><mxGeometry x="55"/></mxCell></object></root>')
        xml = xml.replace("</mxfile>", BLANK[BLANK.index("<diagram"):].replace("page-1", "p2"))
        result = change(xml,[dict(op="update", id="g", label="한글", style={"fontSize":16})])
        self.assertIn('custom="KEEP"', result)
        self.assertIn('x="55"', result)
        self.assertIn('label="한글"', result)
        self.assertEqual(len(summary(parse(result))), 2)

    def test_explicit_path(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d).resolve()
            canvas = Canvas(folder, 1234)
            old = canvas.handle(dict(action="read"))
            self.assertEqual(list(folder.iterdir()), [])
            with self.assertRaises(ValueError):
                canvas.handle(dict(action="save",revision=old["revision"]))
            path = folder/"custom"/"a.drawio"
            result=canvas.handle(dict(action="save",revision=old["revision"],path=str(path)))
            self.assertEqual(result["path"],str(path))
            self.assertTrue(path.is_file())
            path.write_text(BLANK.replace("Page-1","Desktop"),encoding="utf8",newline="\n")
            with self.assertRaises(Conflict):
                canvas.handle(dict(action="save",revision=result["revision"]))
            self.assertIn("Desktop",path.read_text(encoding="utf8"))
            with self.assertRaises(ValueError):
                canvas.handle(dict(action="open",path=str(path)),web=True)
            with self.assertRaises(ValueError):
                canvas.handle(dict(action="save",revision=old["revision"],path=str(path)),web=True)


class EndToEnd(unittest.IsolatedAsyncioTestCase):
    async def test_discovery(self):
        server = make_server(None)
        self.assertFalse(server.instructions)
        catalog = await server.list_tools()
        self.assertEqual(len(catalog), 5)
        for tool in catalog:
            self.assertTrue(tool.description)
            for spec in tool.input_schema["properties"].values():
                self.assertTrue(spec["description"])
        edit = next(t for t in catalog if t.name == "edit_board")
        ops = edit.input_schema["properties"]["operations"]
        ops = ops.get("anyOf",[ops])[0]
        fields = ops["items"]["properties"]
        self.assertEqual(set(fields["op"]["enum"]), {"add", "update", "connect", "remove"})
        self.assertEqual(fields["x"]["type"], "number")
        self.assertTrue(fields["width"].get("exclusiveMinimum") == 0)
        result = summary(parse(change(BLANK, ops["examples"][0])))
        self.assertEqual(result[0]["cells"][-1]["target"], "b")

    async def test_stdio(self):
        with tempfile.TemporaryDirectory() as d:
            with socket.socket() as sock:
                sock.bind(("127.0.0.1",0))
                port = sock.getsockname()[1]
            flags = ["-I"] if sys.flags.isolated else []
            args = flags+["-B","-m","drawio_live","--data",d,"--port",str(port)]
            hub = subprocess.Popen([sys.executable,*args,"serve"],stdin=subprocess.DEVNULL)
            try:
                bridge = Bridge(Path(d),port)
                for _ in range(40):
                    if bridge.ready(): break
                    await asyncio.sleep(.08)
                self.assertTrue(bridge.ready())
                server=StdioServerParameters(command=sys.executable,args=args)
                async with Client(server) as first, Client(server) as second:
                    self.assertEqual(len((await first.list_tools()).tools),5)
                    async def call(client, tool, **params):
                        r=await client.call_tool(tool,params)
                        self.assertFalse(r.is_error,str(r)[:350])
                        return r.structured_content or json.loads(r.content[0].text)

                    folder=Path(d).resolve()
                    original=folder/"한글 folder"/"input.drawio"
                    original.parent.mkdir()
                    original.write_text(BLANK,encoding="utf-8",newline="\n")
                    start=await call(first,"open_board",path=str(original))
                    self.assertEqual(start["path"],str(original))
                    rev=start["revision"]
                    ops=[dict(op="add",id="A",x=10,y=40,label="시작"),dict(op="add",id="B",x=320,y=40,label="끝"),
                         dict(op="connect",id="AB",source="A",target="B")]
                    first_edit=await call(first,"edit_board",revision=rev,operations=ops)
                    stale=await second.call_tool("edit_board",dict(revision=rev,operations=ops))
                    self.assertTrue(stale.is_error)
                    poll=bridge.call("poll",revision=rev)
                    self.assertIn("시작",poll["xml"])
                    ui=bridge.call("update",revision=poll["revision"],xml=poll["xml"].replace("시작","Guest"))
                    result=await call(second,"edit_board",revision=ui["revision"],operations=[dict(op="update",id="B",x=350)])
                    current=await call(first,"read_board",include_xml=True)
                    self.assertIn("Guest",current["xml"])
                    self.assertIn('x="350"',current["xml"])
                    self.assertTrue(current["dirty"])
                    self.assertEqual(original.read_text(encoding="utf-8"),BLANK)
                    path=folder/"elsewhere"/"version A.drawio"
                    saved=await call(first,"save_board",path=str(path))
                    self.assertFalse(saved["dirty"])
                    self.assertIn("Guest",path.read_text(encoding="utf-8"))
                    self.assertEqual(original.read_text(encoding="utf-8"),BLANK)
                    await call(first,"open_board",path=str(original))
                    reopened=await call(second,"open_board",path=str(path))
                    rev=reopened["revision"]
                    preview=asyncio.create_task(first.call_tool("preview_board",{}))
                    for _ in range(100):
                        await asyncio.sleep(.04)
                        task=bridge.call("poll",revision=rev)
                        if task.get("preview"): break
                    png="iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
                    bridge.call("supply",revision=rev,preview=task["preview"],png=png)
                    self.assertEqual((await preview).content[0].data,png)
                    await call(second,"edit_board",xml=BLANK)
                    await call(first,"save_board")
                    self.assertEqual(path.read_text(encoding="utf8"),BLANK)
                    self.assertEqual(len(list(folder.rglob("*.drawio"))),2)
            finally:
                hub.terminate()
                hub.wait(timeout=8)

if __name__ == "__main__":
    unittest.main()
