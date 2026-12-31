"""Separate the host settings location from the file paths supplied by the agent."""
import json
import os
import sys
from pathlib import Path

from .model import LIMIT, check, parse


def default_home():
    # Configuration only. Never a diagram directory.
    if os.environ.get("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"])/"DrawioLive"
    if os.name == "nt":
        prefix = Path(sys.prefix)
        if prefix.parent.parent.name.lower() == "programs":
            return prefix.parents[2]/"DrawioLive"
        return Path.home()/"AppData"/"Local"/"DrawioLive"
    return Path.home()/".config"/"drawio-live"


def config(home):
    path = home/"settings.json"
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else {}


def native_file(path):
    check(isinstance(path, str) and path, "Missing file path")
    file = Path(path)
    check(file.is_absolute() and file.suffix.casefold()==".drawio", "Expected a .drawio path")
    if os.name == "nt":
        check(not getattr(os.path, "isreserved", lambda p: p.is_reserved())(file) and ":" not in str(file)[len(file.drive):], "Invalid Windows file")
    file = file.resolve()
    check(file.suffix.casefold()==".drawio", "Expected a .drawio file")
    return file


def read_file(file):
    check(file.is_file() and file.resolve()==file, "File missing or target changed")
    with file.open("rb") as stream:
        raw = stream.read(LIMIT+1)
    check(len(raw)<=LIMIT, "Diagram exceeds 12 MiB")
    return raw


def validate(data):
    check(0 < len(data) <= LIMIT, "Diagram must be between 1 byte and 12 MiB")
    parse(data.decode("utf-8-sig"))
    return data
