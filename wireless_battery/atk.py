from __future__ import annotations

import time
from typing import Optional

from .hid_io import candidate_entries, close_quietly, drain, enumerate_vid, open_device, safe_product
from .models import DeviceStatus

# ATK / Compx 2.4G receivers, protocol documented by Techxey/atk-mouse-battery.
ATK_VID = 0x373B
ATK_KNOWN_PIDS = {0x10C9, 0x126C}
ATK_PAGE = 0xFF02
ATK_USAGE = 0x0002
REPORT_ID = 0x08
OP_QUERY_BATTERY = 0x04
CHECKSUM = 0x4D
FRAME_LEN = 17


def build_query_frame() -> bytes:
    payload = bytearray(16)
    payload[0] = OP_QUERY_BATTERY
    payload[15] = (CHECKSUM - (sum(payload[:15]) & 0xFF)) & 0xFF
    return bytes([REPORT_ID]) + bytes(payload)


def parse_battery_frame(data: bytes | list[int]) -> Optional[tuple[int, Optional[int]]]:
    """Return (percent, voltage_mv) from a 17-byte ATK battery response frame."""
    raw = bytes(data)
    for start in range(0, max(0, len(raw) - FRAME_LEN + 1)):
        frame = raw[start:start + FRAME_LEN]
        if len(frame) != FRAME_LEN:
            continue
        if frame[0] != REPORT_ID or frame[1] != OP_QUERY_BATTERY:
            continue
        if (sum(frame[1:]) & 0xFF) != CHECKSUM:
            continue
        percent = frame[6]
        voltage = (frame[8] << 8) | frame[9]
        if 0 <= percent <= 100:
            return percent, voltage
    return None


class AtkAdapter:
    key = "atk"
    name = "ATK 鼠标"

    def read(self) -> DeviceStatus:
        status = DeviceStatus(key=self.key, name=self.name)
        try:
            infos = enumerate_vid(ATK_VID)
        except Exception as exc:
            status.error = str(exc)
            return status
        if not infos:
            status.detail = "未检测到 ATK / Compx 2.4G 接收器"
            return status

        candidates = candidate_entries(infos, {ATK_PAGE}, ATK_USAGE)
        # Prefer known receiver ids first when the backend exposes product ids.
        candidates.sort(key=lambda d: 0 if d.get("product_id") in ATK_KNOWN_PIDS else 1)
        if not candidates:
            status.detail = "检测到 ATK 设备，但没有 FF02 厂商 HID 接口"
            status.model = safe_product(infos[0])
            return status

        last_error = ""
        for entry in candidates:
            dev = None
            try:
                dev = open_device(entry["path"])
                drain(dev)
                if dev.write(build_query_frame()) < 0:
                    last_error = "写入查询帧失败"
                    continue
                deadline = time.monotonic() + 0.7
                while time.monotonic() < deadline:
                    data = dev.read(64, 60)
                    if not data:
                        continue
                    parsed = parse_battery_frame(data)
                    if parsed is None:
                        continue
                    percent, voltage = parsed
                    status.model = safe_product(entry) or "ATK / Compx 2.4G 接收器"
                    status.percent = percent
                    status.charging = None
                    status.online = True
                    if voltage:
                        status.detail = f"{voltage} mV"
                    return status
                last_error = "接收器未返回电量，鼠标可能已休眠或关机"
            except Exception as exc:
                last_error = str(exc)
            finally:
                close_quietly(dev)

        status.model = safe_product(candidates[0])
        status.error = last_error or "未读取到 ATK 鼠标电量"
        return status
