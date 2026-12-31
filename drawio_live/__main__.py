"""A stdio server per client, one editor shared by all of them."""
import argparse
import base64
from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from .workspace import default_home
from .hub import identity, serve, Conflict
from .model import change, check, parse, serialize, summary


class Bridge:
    def __init__(self, home, port):
        self.home, self.port = home.resolve(), port

    def request(self, payload=None):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=12 if payload else 0.35)
        try:
            if payload is None:
                conn.request("GET", "/identity")
            else:
                conn.request("POST", "/native", json.dumps(payload, ensure_ascii=False).encode(),
                             {"X-Canvas": "1", "Content-Type": "application/json"})
            response = conn.getresponse()
            result = json.loads(response.read())
            if response.status == 409:
                raise Conflict(result["error"])
            if response.status != 200:
                raise ValueError(result.get("error", "Editor unavailable"))
            return result
        finally:
            conn.close()

    def ready(self):
        try:
            result = self.request()
        except (ConnectionRefusedError, ConnectionResetError, HTTPException, TimeoutError):
            return False
        check(result.get("id") == identity(self.home), "Port occupied by a different service")
        return True

    def ensure(self):
        if self.ready():
            return
        kwargs = {}
        if os.name == "nt":
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
        else:
            kwargs["start_new_session"] = True
        cmd = [sys.executable]
        if sys.flags.isolated:
            cmd.append("-I")
        cmd += ["-B", "-m", "drawio_live", "serve", "--data", str(self.home), "--port", str(self.port)]
        subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, close_fds=True, **kwargs)
        deadline = time.monotonic()+7
        while time.monotonic() < deadline:
            if self.ready():
                return
            time.sleep(.12)
        raise RuntimeError("Local editor did not start. Run drawio-live serve to see diagnostics.")

    def call(self, action, **params):
        self.ensure()
        return self.request(dict(action=action, **params))


def host_path(value):
    return str(Path(value).expanduser().absolute()) if value else ""


def make_server(bridge):
    from functools import wraps
    from mcp.server.mcpserver.exceptions import ToolError
    from mcp import types
    from mcp.server import MCPServer
    from mcp.server.mcpserver import Image

    from typing import Annotated, Literal
    from typing_extensions import Required, TypedDict
    from pydantic import ConfigDict, Field, TypeAdapter, WithJsonSchema

    FilePath = Annotated[str, Field(description="Host .drawio path. Absolute, or relative to the MCP process working directory. No fixed storage folder.")]
    Revision = Annotated[str, Field(description="Optional version from a prior tool result. Rejects stale edits when provided.")]
    Coordinate = Annotated[float, Field(ge=-1e7, le=1e7, allow_inf_nan=False)]
    Size = Annotated[float, Field(gt=0, le=1e7, allow_inf_nan=False)]

    class Operation(TypedDict, total=False):
        __pydantic_config__ = ConfigDict(extra="forbid")
        op: Required[Literal["add", "connect", "update", "remove"]]
        id: Required[Annotated[str, Field(min_length=1, description="New page-unique cell ID for add/connect, existing cell ID for update/remove.")]]
        label: Annotated[str, Field(description="Plain text with optional line breaks.")]
        x: Annotated[Coordinate, Field(description="Left position in parent coordinates. Required for add.")]
        y: Annotated[Coordinate, Field(description="Top position in parent coordinates. Required for add.")]
        width: Annotated[Size, Field(description="Shape width. New shapes default to 160.")]
        height: Annotated[Size, Field(description="Shape height. New shapes default to 64.")]
        source: Annotated[str, Field(description="Existing start cell ID. Required for connect.")]
        target: Annotated[str, Field(description="Existing end cell ID. Required for connect.")]
        parent: Annotated[str, Field(description="Existing layer or group ID for a new cell. Defaults to 1.")]
        style: Annotated[dict, Field(description="draw.io key/value overrides, e.g. {\"fillColor\":\"#CCEEFF\"}. A null value clears that key.")]

    # Keep nested parameters visible in MCP clients that display only inline schema fields.
    InlineOperation = Annotated[Operation, WithJsonSchema(TypeAdapter(Operation).json_schema())]
    Changes = Annotated[list[InlineOperation], Field(
        min_length=1, max_length=500, description="Ordered, atomic cell operations on one page.",
        examples=[[{"op": "add", "id": "a", "x": 20, "y": 30, "label": "A"},
                   {"op": "add", "id": "b", "x": 300, "y": 30, "label": "B"},
                   {"op": "connect", "id": "ab", "source": "a", "target": "b"}]])]

    server = MCPServer(
        "drawio-live", version="1.2.0", log_level="WARNING",
        description="One shared draw.io canvas. url opens the host editor and guest_url opens the same editor via Tailscale. Live changes stay in memory until saved.")
    read = types.ToolAnnotations(readOnlyHint=True, openWorldHint=False)
    mutate = types.ToolAnnotations(destructiveHint=True, openWorldHint=False)

    def tool(**options):
        def register(fn):
            @wraps(fn)
            def wrapped(*args, **kwargs):
                try:
                    return fn(*args, **kwargs)
                except (ValueError, OSError, TypeError, HTTPException, RuntimeError) as exc:
                    raise ToolError(str(exc)) from exc
            return server.tool(**options)(wrapped)
        return register

    @tool(annotations=mutate)
    def open_board(path: FilePath = "", discard: Annotated[bool, Field(
            description="Allow opening a different file when the canvas has unsaved changes.")] = False) -> dict:
        """Start or join the shared editor. With a path, open that host file. Without a path, return the current canvas (initially blank). Returns local and guest URLs."""
        if path:
            return bridge.call("open", path=host_path(path), discard=discard)
        result = bridge.call("read")
        result.pop("xml")
        return result

    @tool(annotations=read)
    def read_board(include_xml: Annotated[bool, Field(
            description="True returns full uncompressed XML. False returns structured cells.")] = False) -> dict:
        """Read the live canvas including unsaved browser edits, page and cell IDs, labels, geometry, styles and edge endpoints."""
        result = bridge.call("read")
        doc = parse(result.pop("xml"))
        if include_xml:
            result["xml"] = serialize(doc)
        else:
            result["pages"] = summary(doc)
        return result

    @tool(annotations=mutate)
    def edit_board(operations: Annotated[Changes | None, Field(description="Cell changes on one page. Optional when supplying XML.")] = None,
                   xml: Annotated[str, Field(description="Complete mxfile or mxGraphModel XML to replace the canvas instead of cell operations.")] = "",
                   page_id: Annotated[str, Field(description="Page ID for operations. Empty means first page.")] = "",
                   revision: Revision = "") -> dict:
        """Update the live drawing with either operations or XML. add creates a shape, connect creates an edge, update changes supplied fields, remove takes op and id. File writes are separate."""
        check((operations is not None) != bool(xml), "Expected either operations or XML.")
        latest = bridge.call("read")
        if revision and latest["revision"] != revision:
            raise Conflict("Revision mismatch. Canvas unchanged.")
        if operations is not None:
            xml = change(latest["xml"], operations, page_id)
        return bridge.call("update", xml=xml, revision=latest["revision"])

    @tool(annotations=mutate)
    def save_board(path: FilePath = "", overwrite: Annotated[bool, Field(
            description="Allow replacing an existing destination or a file changed outside this editor.")] = False,
            revision: Revision = "") -> dict:
        """Save the live drawing as a native draw.io file at the specified host path. An omitted path saves to the currently open file. A new path becomes the active file."""
        if not revision:
            revision = bridge.call("read")["revision"]
        return bridge.call("save", revision=revision, path=host_path(path), overwrite=overwrite)

    @tool(annotations=read, structured_output=False)
    def preview_board() -> Image:
        """Render the current page as a PNG through an open editor tab."""
        current = bridge.call("read")
        result = bridge.call("preview", revision=current["revision"])
        return Image(data=base64.b64decode(result["png"]), format="png")

    return server


def main():
    p = argparse.ArgumentParser(description="drawio-live")
    p.add_argument("mode", nargs="?", default="mcp", choices=["mcp", "serve", "start"])
    p.add_argument("--data", type=Path)
    p.add_argument("--port", type=int, default=41874)
    args = p.parse_args()
    home = args.data or default_home()
    bridge = Bridge(home, args.port)
    if args.mode == "serve":
        serve(home, args.port)
    elif args.mode == "start":
        print(bridge.call("read")["url"])
    else:
        make_server(bridge).run(transport="stdio")


if __name__ == "__main__":
    main()
