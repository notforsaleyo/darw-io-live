"""One loopback editor process serializes saves from every client."""
import base64
import hashlib
import json
import os
import re
import secrets
import tempfile
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from .workspace import config, native_file, read_file, validate

from .model import BLANK, LIMIT, check

HERE = Path(__file__).parent


def atomic(path, data, new=False):
    # Never overwrite another application's temporary file, including beside a repository diagram.
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".drawio-live-", suffix=".tmp")
    tmp = Path(tmp)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if new:
            try:
                if os.name == "nt":
                    tmp.rename(path)
                else:
                    os.link(tmp, path)
            except FileExistsError:
                raise Conflict("File already exists.") from None
        else:
            tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def identity(home):
    return "drawio-live-v2-" + digest(os.path.normcase(str(home.resolve())).encode())


class Conflict(ValueError):
    pass


class Canvas:
    def __init__(self, home, port):
        self.home = home.resolve()
        self.port = port
        self.lock = threading.Condition()
        self.last = time.monotonic()
        self.preview = None
        self.path = None
        self.data = BLANK.encode()
        self.disk = self.data
        self.view = secrets.token_hex(12)
        settings = config(self.home)
        self.tailnet = settings.get("tailnet")
        self.guest_origin = None
        if self.tailnet:
            opts = self.tailnet
            check(opts["scheme"] in ("https", "http") and opts["login"]
                  and re.fullmatch(r"[a-z0-9.-]+\.ts\.net", opts["host"]), "Invalid Tailscale settings")
            self.guest_origin = opts["scheme"] + "://" + opts["host"]

    def revision(self):
        return digest(self.view.encode() + self.data)

    def info(self, web=False):
        result = dict(revision=self.revision(), view=self.view, dirty=self.data != self.disk,
                      filename=self.path.name if self.path else None)
        if not web:
            result.update(path=str(self.path) if self.path else None,
                          url=f"http://localhost:{self.port}/")
            if self.guest_origin:
                result["guest_url"] = self.guest_origin + "/"
        return result

    def handle(self, req, web=False):
        with self.lock:
            self.last = time.monotonic()
            action = req["action"]
            if web:
                check(action in {"poll","update","save","supply"} and "path" not in req
                      and "overwrite" not in req, "Host file paths are only available to MCP")
            if action == "open":
                target = native_file(req["path"]) if req.get("path") else None
                if target and target == self.path and self.data != self.disk and not req.get("discard"):
                    return self.info()
                if self.data != self.disk and not req.get("discard"):
                    raise Conflict("The current canvas has unsaved edits. discard=true replaces them.")
                raw = validate(read_file(target)) if target else BLANK.encode()
                self.path = target
                self.disk = self.data = raw
                self.view = secrets.token_hex(12)
                self.lock.notify_all()
                return self.info()
            if action == "read":
                return dict(self.info(), xml=self.data.decode("utf-8-sig"))
            rev = self.revision()
            if action == "poll":
                info = self.info(True)
                if req.get("revision") != rev:
                    info["xml"] = self.data.decode("utf-8-sig")
                elif self.preview and self.preview["revision"] == rev:
                    info["preview"] = self.preview["key"]
                return info
            if req.get("revision") != rev:
                raise Conflict("Revision mismatch. Canvas unchanged.")
            if action == "update":
                self.data = validate(req["xml"].replace("\r\n","\n").encode())
                self.lock.notify_all()
                return self.info(web)
            if action == "save":
                target = native_file(req["path"]) if req.get("path") else self.path
                check(target is not None, "A save path is required for an untitled diagram.")
                exists = target.exists()
                if not req.get("overwrite"):
                    if target == self.path:
                        if not exists or read_file(target) != self.disk:
                            raise Conflict("File changed on disk. overwrite=true allows replacement.")
                    elif exists:
                        raise Conflict("Destination exists. overwrite=true allows replacement.")
                target.parent.mkdir(parents=True, exist_ok=True)
                data = self.data.replace(b"\r\n", b"\n")
                atomic(target, data, new=not exists)
                self.path = target
                self.disk = self.data = data
                return self.info(web)
            if action == "preview":
                check(self.preview is None, "Preview in progress")
                job = dict(key=secrets.token_hex(12), revision=rev, data=None)
                self.preview = job
                try:
                    ok = self.lock.wait_for(lambda: job["data"] is not None or
                                            self.revision() != rev, timeout=8)
                    check(ok, "PNG export requires a connected editor tab.")
                    check(self.revision() == rev and job["data"], "No PNG for this revision.")
                    return {"png":job["data"]}
                finally:
                    self.preview = None
            if action == "supply":
                job = self.preview
                check(job and job["key"] == req["preview"], "Preview expired")
                png = req["png"]
                check(not png or base64.b64decode(png, validate=True).startswith(b"\x89PNG\r\n\x1a\n"),
                      "Expected PNG")
                job["data"] = png
                self.lock.notify_all()
                return {"ok":True}
            raise ValueError("Unknown operation")


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(15)

    def log_message(self, *args):
        pass

    def respond(self, code, raw, kind="application/json"):
        if not isinstance(raw, bytes):
            raw = json.dumps(raw, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Content-Type", kind+"; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "strict-origin")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "default-src 'none'; frame-src https://embed.diagrams.net; "
                         "style-src 'unsafe-inline'; script-src 'self'; connect-src 'self'; "
                         "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(raw)

    def allowed_origin(self):
        if not self.server.guest:
            host = self.headers.get("Host")
            if host in (f"localhost:{self.server.server_port}", f"127.0.0.1:{self.server.server_port}"):
                return "http://"+host
            return None

        opts = self.server.canvas.tailnet
        if self.headers.get_all("Tailscale-User-Login") != [opts["login"]] or "Tailscale-Funnel-Request" in self.headers:
            return None
        # Serve 1.104.5 omits the scheme on HTTP requests. HTTPS always needs the explicit header.
        scheme = self.headers.get_all("X-Forwarded-Proto")
        if (scheme or ["http"]) != [opts["scheme"]]:
            return None
        hosts = {opts["host"]}
        if opts["scheme"] == "http":
            hosts.add(opts["host"].split(".")[0])
            if opts.get("ip"):
                hosts.add(opts["ip"])
        forwarded = self.headers.get("X-Forwarded-Host","").lower()
        suffix = ":443" if opts["scheme"] == "https" else ":80"
        host = forwarded.removesuffix(suffix)
        if host in hosts:
            return opts["scheme"]+"://"+host
        return None

    def do_GET(self):
        if not self.allowed_origin():
            return self.respond(403, {"error":"This editor is limited to the configured Tailscale account."})
        route = self.path.split("?")[0]
        if route == "/identity" and not self.server.guest:
            return self.respond(200, {"id": identity(self.server.canvas.home)})
        if route == "/":
            return self.respond(200, (HERE/"index.html").read_bytes(), "text/html")
        if route == "/sync.js":
            return self.respond(200, (HERE/"sync.js").read_bytes(), "text/javascript")
        self.respond(404, {})

    def do_POST(self):
        origin = self.allowed_origin()
        source = self.headers.get("Origin", None if self.server.guest else origin)
        native = (not self.server.guest and self.path == "/native" and "Origin" not in self.headers
                  and "Sec-Fetch-Site" not in self.headers and "X-Forwarded-For" not in self.headers)
        if not (origin and (native or self.path == "/api") and self.headers.get("X-Canvas") == "1"
                and source == origin
                and self.headers.get("Sec-Fetch-Site", "same-origin") == "same-origin"
                and self.headers.get_content_type() == "application/json"):
            return self.respond(403, {"error": "Invalid origin or request"})
        try:
            length = int(self.headers["Content-Length"])
            check(0 < length <= LIMIT*2, "Request size limit exceeded")
            req = json.loads(self.rfile.read(length))
            result = self.server.canvas.handle(req, web=not native)
        except Conflict as e:
            return self.respond(409, {"error": str(e)})
        except (ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError) as e:
            return self.respond(400, {"error": str(e)[:200]})
        except OSError:
            return self.respond(500, {"error": "Local storage unavailable. Check disk and permissions."})
        self.respond(200, result)


class LocalServer(ThreadingHTTPServer):
    allow_reuse_address = False
    guest = False

    def server_bind(self):
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def serve(home, port):
    with LocalServer(("127.0.0.1", port), Handler) as server:
        server.canvas = Canvas(home, port)
        opts = server.canvas.tailnet
        if opts:
            with LocalServer(("127.0.0.1", opts["port"]), Handler) as web:
                web.canvas = server.canvas
                web.guest = True
                thread = threading.Thread(target=web.serve_forever, daemon=True)
                thread.start()
                try:
                    server.serve_forever()
                finally:
                    web.shutdown()
        else:
            server.timeout = 3
            while server.canvas.data != server.canvas.disk or time.monotonic() - server.canvas.last < 8*3600:
                server.handle_request()
