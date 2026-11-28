"""Read `libinput record` files without a YAML library.

A recording lists one or more devices. Each has an `absinfo` map and an
`events` list of `[sec, usec, type, code, value]` lines; frames end at
SYN_REPORT. Parsing the lines with a regex keeps this dependency-free and
fast on multi-megabyte recordings.
"""
import re
from dataclasses import dataclass, field

EV_SYN, SYN_REPORT = 0, 0

_NODE = re.compile(r"^- node:\s*(\S+)")
_NAME = re.compile(r'^\s+name:\s*"(.*)"')
_ABSINFO = re.compile(r"^\s+(\d+):\s*\[(-?\d+),\s*(-?\d+),\s*(-?\d+),\s*(-?\d+),\s*(-?\d+)\]")
_EVENT = re.compile(r"^\s+- \[\s*(\d+),\s*(\d+),\s*(\d+),\s*(\d+),\s*(-?\d+)\]")


@dataclass
class AbsInfo:
    minimum: int
    maximum: int
    resolution: int


@dataclass
class Device:
    node: str
    name: str = ""
    absinfo: dict = field(default_factory=dict)  # code -> AbsInfo
    frames: list = field(default_factory=list)  # [(time_us, [(type, code, value)])]


def parse(lines):
    """Parse recording lines into a list of Devices."""
    devices, dev, section, pending = [], None, None, []
    for line in lines:
        m = _NODE.match(line)
        if m:
            dev = Device(node=m.group(1))
            devices.append(dev)
            section, pending = None, []
            continue
        if dev is None:
            continue
        stripped = line.strip()
        if stripped == "absinfo:":
            section = "absinfo"
            continue
        if stripped == "events:":
            section = "events"
            continue
        m = _NAME.match(line)
        if m and not dev.name:
            dev.name = m.group(1)
            continue
        if section == "absinfo":
            m = _ABSINFO.match(line)
            if m:
                code, lo, hi, _fuzz, _flat, res = map(int, m.groups())
                dev.absinfo[code] = AbsInfo(lo, hi, res)
                continue
            if not stripped.startswith("#"):
                section = None
        if section == "events":
            m = _EVENT.match(line)
            if not m:
                continue
            sec, usec, etype, code, value = map(int, m.groups())
            if etype == EV_SYN and code == SYN_REPORT:
                dev.frames.append((sec * 1_000_000 + usec, pending))
                pending = []
            else:
                pending.append((etype, code, value))
    return devices


def load(path):
    with open(path) as f:
        return parse(f)
