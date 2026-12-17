from __future__ import annotations

import time
from typing import Callable, Optional

from .hid_io import close_quietly, descriptor_for, enumerate_vid, open_device
from .models import DeviceStatus

# Razer BlackShark V2 Pro / headset families (1532:xxxx).
# Protocol selection follows the HID report descriptor, as in the community
# Battery Tray project (MIT) and OpenRazer capture notes.
RAZER_VID = 0x1532
HEADSET_PIDS = {0x0528, 0x0536, 0x053A, 0x0550, 0x0552, 0x0555, 0x0556, 0x0557, 0x1014}
HEADSET_WORDS = ("headset", "barracuda", "blackshark", "kraken", "nari")


def _drain(dev, size: int = 64) -> None:
    for _ in range(64):
        try:
            if not dev.read(size, 5):
                break
        except Exception:
            break


def _pi_value(r, param: int) -> Optional[int]:
    raw = bytes(r)
    i = raw.find(b"PI")
    if i >= 0 and len(raw) > i + 13 and raw[i + 10] == param and raw[i + 11] == 1:
        return raw[i + 13]
    return None


def _pa_read(dev, frame: Callable[[int], bytes], params: tuple[int, int], before: Optional[bytes] = None):
    def ask(param: int) -> Optional[int]:
        for _ in range(3):
            try:
                if before:
                    dev.write(before)
                    time.sleep(0.035)
                dev.write(frame(param))
                end = time.monotonic() + 0.3
                while time.monotonic() < end:
                    raw = dev.read(64, 50)
                    if not raw:
                        continue
                    value = _pi_value(raw, param)
                    if value is not None:
                        return value
            except Exception:
                return None
        return None

    _drain(dev)
    level = ask(params[0])
    if level is None:
        return None
    charging = ask(params[1])
    return min(level, 100), None if charging is None else bool(charging)


def _pa2_frame(length: int, kind: int, typ: int, cmd: int, arg: int = 0) -> bytes:
    b = bytearray(64)
    b[0], b[1], b[2], b[5], b[6], b[7], b[9], b[10], b[11] = 2, 0x80, length, 0x50, 0x41, kind, typ, cmd, arg
    return bytes(b)


def proto_pa2(dev):
    try:
        return _pa_read(
            dev,
            lambda p: _pa2_frame(8, 0x08, 3, p),
            (0x21, 0x2A),
            _pa2_frame(7, 0x0E, 2, 0xE1, 1),
        )
    finally:
        try:
            dev.write(_pa2_frame(7, 0x0E, 2, 0xE1, 0))
        except Exception:
            pass


def proto_pa1(dev):
    def frame(p: int) -> bytes:
        return bytes([1, 0x80, 8, 0x50, 0x41, 8, 8, 3, p, 0, 0]) + bytes(53)

    return _pa_read(dev, frame, (0x21, 0x2A))


BLOB_QUERY = bytes([0xFF, 0x0A, 0x00, 0xFD, 0x04, 0x12, 0xF1, 0x02, 0x05]) + bytes(55)


def proto_blob(dev):
    dev.send_feature_report(BLOB_QUERY)
    time.sleep(0.05)
    r = bytes(dev.get_feature_report(0xFF, 64))
    if len(r) > 14 and r[0] == 0xFF and r[14]:
        return min(r[14], 100), r[9] == 0x05
    return None


def _std_frame(tid: int, cmd: int) -> bytes:
    req = bytearray(90)
    req[1], req[5], req[6], req[7] = tid, 2, 0x07, cmd
    for b in req[2:88]:
        req[88] ^= b
    return bytes(req)


def _std_query(dev, tid: int, cmd: int) -> Optional[int]:
    dev.send_feature_report(b"\x00" + _std_frame(tid, cmd))
    for _ in range(10):
        time.sleep(0.06)
        r = list(dev.get_feature_report(0, 91))
        d = r[1:91] if len(r) >= 91 else r
        if len(d) < 90:
            return None
        if d[0] == 0x01:  # busy
            continue
        return d[9] if d[0] == 0x02 and d[6] == 0x07 and d[7] == cmd else None
    return None


def proto_std(dev):
    for tid in (0x3F, 0x1F, 0xFF):
        raw = _std_query(dev, tid, 0x80)
        if raw:
            charging = _std_query(dev, tid, 0x84)
            return round(raw * 100 / 255), None if charging is None else bool(charging)
    return None


def report_kinds(desc: bytes) -> set[tuple[str, int]]:
    """Return ('in' | 'out' | 'feat', report_id) pairs parsed from a HID report descriptor."""
    kinds: set[tuple[str, int]] = set()
    rid = 0
    i = 0
    while i < len(desc):
        b = desc[i]
        n = (0, 1, 2, 4)[b & 3]
        val = int.from_bytes(desc[i + 1:i + 1 + n], "little")
        tag = b & 0xFC
        if tag == 0x84:
            rid = val
        elif tag in (0x80, 0x90, 0xB0):
            kinds.add(({0x80: "in", 0x90: "out", 0xB0: "feat"}[tag], rid))
        i += 1 + n
    return kinds


def protocols_for(kinds: set[tuple[str, int]], entry: dict, descriptor: bytes = b""):
    table = (
        (proto_pa2, ("out", 2)),
        (proto_pa1, ("out", 1)),
        (proto_blob, ("feat", 0xFF)),
        (proto_std, ("feat", 0)),
    )
    name = (entry.get("product_string") or "").lower()
    known = entry.get("product_id") in HEADSET_PIDS or any(w in name for w in HEADSET_WORDS)
    if not kinds:
        # Some hidapi builds do not expose a report descriptor. For the known
        # headset family, try the documented read-only queries in order.
        return [p for p, _ in table] if known else [proto_std]
    return [p for p, k in table if k in kinds and (known or p is proto_std)]


class RazerAdapter:
    key = "razer"
    name = "雷蛇 旋风黑鲨 V2 Pro"

    def read(self) -> DeviceStatus:
        status = DeviceStatus(key=self.key, name=self.name)
        try:
            infos = enumerate_vid(RAZER_VID)
        except Exception as exc:
            status.error = str(exc)
            return status
        if not infos:
            status.detail = "未检测到雷蛇耳机 2.4G 接收器"
            return status

        candidates = []
        for entry in infos:
            pid = entry.get("product_id")
            name = (entry.get("product_string") or "").lower()
            if pid in HEADSET_PIDS or any(w in name for w in HEADSET_WORDS):
                candidates.append(entry)
        if not candidates:
            status.detail = "检测到雷蛇设备，但没有耳机接收器"
            return status

        last_error = ""
        for entry in candidates:
            dev = None
            try:
                dev = open_device(entry["path"])
                desc = descriptor_for(dev)
                kinds = report_kinds(desc) if desc else set()
                for proto in protocols_for(kinds, entry, desc):
                    try:
                        result = proto(dev)
                    except Exception as exc:
                        last_error = str(exc)
                        continue
                    if result:
                        percent, charging = result
                        status.percent = min(int(percent), 100)
                        status.charging = charging
                        status.online = True
                        status.model = (entry.get("product_string") or "Razer BlackShark V2 Pro").strip()
                        return status
            except Exception as exc:
                last_error = str(exc)
            finally:
                close_quietly(dev)

        status.model = (candidates[0].get("product_string") or "").strip()
        status.error = last_error or "接收器已找到，但耳机未响应（可能已关机或休眠）"
        return status
