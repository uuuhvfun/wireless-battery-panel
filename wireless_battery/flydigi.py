from __future__ import annotations

import threading
import time
from typing import Optional

from .hid_io import candidate_entries, close_quietly, drain, enumerate_vid, open_device, safe_product
from .models import DeviceStatus

# Flydigi Vader 5 Pro 2.4G receiver.
FLYDIGI_VID = 0x37D7
FLYDIGI_PID = 0x2401
FLYDIGI_PAGE = 0xFFA0
FLYDIGI_USAGE = 0x0001
REQUEST_LEN = 33
MIN_GAP = 1.5

_lock = threading.Lock()
_last_request = 0.0
_mac = ""


def build_request() -> bytes:
    # 00 5A A5 01 02 03 ... ; checksum = (0x01 + 0x02) & 0xFF
    return bytes([0x00, 0x5A, 0xA5, 0x01, 0x02, 0x03]) + bytes(REQUEST_LEN - 6)


def parse_info_reply(data: bytes | list[int]) -> Optional[tuple[int, Optional[bool], int, int, str]]:
    """Return (percent, charging, device_type, connection, mac_text) from an INFO reply."""
    raw = bytes(data)
    for start in range(0, max(0, len(raw) - 16)):
        if raw[start:start + 3] != b"\x5a\xa5\x01":
            continue
        info = raw[start:]
        if len(info) < 17:
            continue
        if info[4] != 0x00:  # packet index; only packet 0 carries the status block
            continue
        device_type = info[5]
        if device_type == 0:
            continue
        connection = info[6]
        battery = info[11]
        status_nibble = battery >> 4
        level = battery & 0x0F
        charging: Optional[bool]
        if status_nibble == 2:  # fully charged; level nibble may be 0
            charging = False
            percent = 100
        elif status_nibble in (0, 1):
            if level == 0:
                return None
            charging = status_nibble == 1
            percent = min(level * 20, 100)
        else:
            charging = None
            if level == 0:
                return None
            percent = min(level * 20, 100)
        mac_bytes = info[7:11]
        mac = ":".join(f"{b:02X}" for b in reversed(mac_bytes)) if any(mac_bytes) else ""
        return percent, charging, device_type, connection, mac
    return None


def _connection_text(value: int) -> str:
    return {1: "有线", 2: "2.4G 接收器", 3: "蓝牙"}.get(value, "")


class FlydigiAdapter:
    key = "flydigi"
    name = "飞智 黑武士 5 Pro"

    def read(self) -> DeviceStatus:
        global _last_request, _mac
        status = DeviceStatus(key=self.key, name=self.name)
        try:
            infos = enumerate_vid(FLYDIGI_VID)
        except Exception as exc:
            status.error = str(exc)
            return status
        infos = [d for d in infos if d.get("product_id") == FLYDIGI_PID]
        if not infos:
            status.detail = "未检测到 黑武士 5 Pro 2.4G 接收器"
            return status

        candidates = candidate_entries(infos, {FLYDIGI_PAGE}, FLYDIGI_USAGE)
        if not candidates:
            status.detail = "检测到飞智设备，但没有 FFA0 厂商 HID 接口"
            status.model = safe_product(infos[0])
            return status

        with _lock:
            wait = MIN_GAP - (time.monotonic() - _last_request)
            if wait > 0:
                time.sleep(wait)
            _last_request = time.monotonic()

            last_error = ""
            for entry in candidates:
                dev = None
                try:
                    dev = open_device(entry["path"])
                    drain(dev)
                    if dev.write(build_request()) < 0:
                        last_error = "写入查询帧失败"
                        continue
                    deadline = time.monotonic() + 0.9
                    while time.monotonic() < deadline:
                        data = dev.read(64, 80)
                        if not data:
                            continue
                        parsed = parse_info_reply(data)
                        if parsed is None:
                            continue
                        percent, charging, _device_type, connection, mac = parsed
                        status.model = safe_product(entry) or "Flydigi Vader 5 Pro 2.4G 接收器"
                        status.percent = percent
                        status.charging = charging
                        status.online = True
                        conn = _connection_text(connection)
                        if mac:
                            _mac = mac
                        detail_parts = [conn] if conn else []
                        if mac:
                            detail_parts.append(f"MAC {mac}")
                        status.detail = " · ".join(detail_parts)
                        return status
                    last_error = "手柄未响应，可能已关机或休眠"
                except Exception as exc:
                    last_error = str(exc)
                finally:
                    close_quietly(dev)

            status.model = safe_product(candidates[0])
            status.error = last_error or "未读取到黑武士 5 Pro 电量"
            return status
