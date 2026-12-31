"""Work on the diagram's native XML. Keep wrapper objects, custom data and other pages."""
import base64
import html
import math
import re
import zlib
from urllib.parse import unquote
from xml.etree import ElementTree as ET

from defusedxml.ElementTree import fromstring
from defusedxml.common import DefusedXmlException

LIMIT = 12 * 1024 * 1024
BLANK = ('<mxfile compressed="false"><diagram id="page-1" name="Page-1">'
         '<mxGraphModel page="0" grid="1" gridSize="10" adaptiveColors="auto"><root>'
         '<mxCell id="0"/><mxCell id="1" parent="0"/>'
         '</root></mxGraphModel></diagram></mxfile>')


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def elements(page):
    root = page.find("mxGraphModel/root")
    check(root is not None, "Missing mxGraphModel/root")
    entries = {}
    for obj in root:
        cell = obj if obj.tag == "mxCell" else obj.find("mxCell")
        check(cell is not None, "Missing mxCell")
        key = obj.get("id") or cell.get("id")
        check(key and key not in entries, f"Missing or duplicate cell ID: {key}")
        entries[key] = (obj, cell)
    check(entries and any(not c.get("parent") for _, c in entries.values()), "Missing root cell")
    return root, entries


def parse(xml):
    check(isinstance(xml, str) and 0 < len(xml.encode()) <= LIMIT, "Invalid XML size (12 MiB max)")
    try:
        doc = fromstring(xml, forbid_dtd=True)
        if doc.tag == "mxGraphModel":
            model, doc = doc, ET.Element("mxfile")
            ET.SubElement(doc, "diagram", id="page-1", name="Page-1").append(model)
        check(doc.tag == "mxfile" and len(doc), "Expected mxfile or mxGraphModel")
        seen = set()
        budget = LIMIT
        for i, p in enumerate(doc, 1):
            check(p.tag == "diagram", "Expected a diagram page")
            if not p.get("id"):
                p.set("id", f"page-{i}")
            check(p.get("id") not in seen, "Duplicate page ID")
            seen.add(p.get("id"))
            if not len(p):
                raw = (p.text or "").strip()
                if not raw.startswith("<"):
                    inflater = zlib.decompressobj(-15)
                    data = inflater.decompress(base64.b64decode(raw), budget + 1)
                    check(inflater.eof and len(data) <= budget, "Invalid or oversized compressed page")
                    budget -= len(data)
                    raw = unquote(data.decode(), errors="strict")
                p.append(fromstring(raw, forbid_dtd=True))
                p.text = None
            check(len(p) == 1 and p[0].tag == "mxGraphModel", "Invalid diagram page")
            elements(p)
        doc.set("compressed", "false")
        return doc
    except (ET.ParseError, DefusedXmlException, zlib.error, LookupError, RecursionError) as e:
        raise ValueError("Invalid or unsupported diagram XML") from e


def serialize(doc):
    return ET.tostring(doc, encoding="unicode")


def summary(doc):
    pages = []
    for page in doc:
        cells = []
        for key, (obj, cell) in elements(page)[1].items():
            if "parent" not in cell.attrib:
                continue
            item = {"id": key, "label": obj.get("label", cell.get("value", "")),
                    "kind": "edge" if cell.get("edge") == "1" else
                    "shape" if cell.get("vertex") == "1" else "layer"}
            item.update({k: cell.attrib[k] for k in ("source", "target", "parent") if k in cell.attrib})
            g = cell.find("mxGeometry")
            if g is not None:
                item["geometry"] = {k: v for k, v in g.items() if k != "as"}
            if "style" in cell.attrib:
                item["style"] = re.sub(r"image=[^;]*;?base64,[^;]+", "image=(embedded)", cell.get("style"))[:480]
            cells.append(item)
        pages.append({"id": page.get("id"), "name": page.get("name"), "cells": cells})
    return pages


def change(xml, operations, page_id=""):
    doc = parse(xml)
    page = next((p for p in doc if p.get("id") == page_id), None) if page_id else doc[0]
    check(page is not None, "Unknown page ID")
    root, table = elements(page)
    check(0 < len(operations) <= 500, "Provide 1-500 operations")
    for op in operations:
        check(isinstance(op, dict), "Each operation must be an object")
        action, key = op.get("op"), op.get("id")
        check(isinstance(key, str) and key, "A cell id is required")
        extra = set(op) - {"op", "id", "label", "style", "x", "y", "width", "height",
                           "source", "target", "parent"}
        check(not extra, f"Unknown fields: {extra}")
        if action in ("add", "connect"):
            check(key not in table, f"Cell {key} already exists")
            edge = action == "connect"
            parent = op.get("parent", "1")
            check(parent in table, "Provide an existing parent layer or group ID")
            style = ("edgeStyle=orthogonalEdgeStyle;rounded=1;endArrow=classic;html=1;" if edge
                     else "rounded=1;whiteSpace=wrap;html=1;fontSize=15;")
            obj = cell = ET.SubElement(root, "mxCell", id=key, parent=parent, style=style,
                                       **{"edge" if edge else "vertex": "1"})
            table[key] = obj, cell
            geom = {"relative": "1"} if edge else {"width": "160", "height": "64"}
            ET.SubElement(cell, "mxGeometry", {**geom, "as": "geometry"})
            if edge:
                check(op.get("source") and op.get("target"), "connect needs source and target")
            else:
                check("x" in op and "y" in op, "add needs x and y")
        else:
            check(action in ("update", "remove") and key in table, f"Invalid operation or unknown ID: {key}")
            obj, cell = table[key]
            check(cell.get("vertex") == "1" or cell.get("edge") == "1", "Cannot edit layers or root here")
            check("parent" not in op, "Only new shapes can set a parent")
            if action == "remove":
                check(len(op) == 2, "remove only takes op and id")
                check(not any(key in (c.get("source"), c.get("target"), c.get("parent"))
                              for _, c in table.values()), "Remove connected edges and children first")
                root.remove(obj)
                del table[key]
                continue
        if "style" in op:
            style = op["style"]
            check(isinstance(style, dict), "style must be a map of properties")
            parts = [s for s in cell.get("style", "").split(";") if s and s.split("=", 1)[0] not in style]
            for name, value in style.items():
                check(re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]*", name) and ";" not in str(value),
                      "Invalid style property")
                if value is not None:
                    parts.append(f"{name}={value}")
            cell.set("style", ";".join(parts) + ";")
        if "label" in op:
            label = op["label"]
            check(isinstance(label, str), "label must be text")
            if "html=1" in cell.get("style", "").split(";"):
                label = html.escape(label, quote=False).replace("\n", "<br>")
            if obj is cell:
                cell.set("value", label)
            else:
                obj.set("label", label)
        for name in ("source", "target"):
            if name in op:
                check(cell.get("edge") == "1" and op[name] in table and op[name] != key,
                      "Edge endpoints must be existing IDs")
                cell.set(name, op[name])
        for name in ("x", "y", "width", "height"):
            if name in op:
                value = op[name]
                g = cell.find("mxGeometry")
                check(g is not None and cell.get("vertex") == "1" and type(value) in (int, float)
                      and abs(value) <= 1e7 and math.isfinite(value)
                      and (name in ("x", "y") or value > 0), f"Invalid shape {name}")
                g.set(name, str(int(value) if isinstance(value, float) and value.is_integer() else value))
    return serialize(doc)
