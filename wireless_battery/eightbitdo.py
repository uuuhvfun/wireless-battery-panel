from __future__ import annotations

import time
from typing import Optional

from .hid_io import candidate_entries, close_quietly, drain, enumerate_vid, open_device, safe_product
from .models import DeviceStatus

# 8BitDo controllers / 2.4G dongles. Different models expose a vendor HID
# collection with different read-only battery queries:
#   Ultimate 2 Wireless (2dc8:310b / ff7a:0001): 81 04 21 01 00 00 06 -> percent at byte 18
#   Ultimate 3C+ (2dc8:2069 / ffa0:0001):        81 85 c0             -> CRC-checked percent at byte 21
# Other models only report battery over Bluetooth, or require firmware support.
EIGHTBITDO_VID = 0x2DC8
PAGES = {0xFF7A, 0xFFA0}
USAGE = 0x0001
REPORT_SIZE = 64
QUERY_ULTIMATE2 = bytes([0x81, 0x04, 0x21, 0x01, 0x00, 0x00, 0x06])
ANSWER_ULTIMATE2 = bytes([0x02, 0x04, 0x04, 0x00, 0x21, 0x01])
QUERY_3C = bytes([0x81, 0x85, 0xC0])


def frame(raw: bytes, size: int = REPORT_SIZE) -> bytes:
    return raw.ljust(size, b"\x00")[:size]


def crc16_modbus(data: bytes | bytearray) -> int:
    crc = 0xFFFF
    for value in data:
        crc ^= value
        for _ in range(8):
            crc = ((crc >> 1) ^ 0xA001) if (crc & 1) else (crc >> 1)
    return crc & 0xFFFF


def parse_ultimate2_answer(data: bytes | list[int]) -> Optional[int]:
    raw = bytes(data)
    if len(raw) > 23 and raw.startswith(ANSWER_ULTIMATE2):
        level = raw[18]
        if 1 <= level <= 100:
            return level
    return None


def parse_3c_answer(data: bytes | list[int]) -> Optional[int]:
    raw = bytes(data)
    if len(raw) < 24:
        return None
    if raw[0] != 0x02 or raw[1] not in (0x04, 0x05) or raw[4] != 0xC0:
        return None
    length = raw[6]
    if length < 6 or length > REPORT_SIZE - 18 or len(raw) < 18 + length:
        return None
    body = raw[18:18 + length]
    stored = raw[8] | (raw[9] << 8)
    if stored != crc16_modbus(body):
        return None
    level = raw[21]
    return level if 1 <= level <= 100 else None


def _ask(dev, request: bytes, parser, timeout: float = 0.35) -> Optional[int]:
    drain(dev)
    if dev.write(frame(request)) < 0:
        return None
    deadline = time.monotonic() + timeout
    frames = 0
    while frames < 8 and time.monotonic() < deadline:
        raw = dev.read(REPORT_SIZE, min(50, max(1, int((deadline - time.monotonic()) * 1000))))
        if not raw:
            continue
        frames += 1
        level = parser(raw)
        if level is not None:
            return level
    return None


class EightBitDoAdapter:
    key = "eightbitdo"
    name = "八位堂手柄"

    def read(self) -> DeviceStatus:
        status = DeviceStatus(key=self.key, name=self.name)
        try:
            infos = enumerate_vid(EIGHTBITDO_VID)
        except Exception as exc:
            status.error = str(exc)
            return status
        if not infos:
            status.detail = "未检测到 8BitDo 2.4G 接收器"
            return status

        candidates = candidate_entries(infos, PAGES, USAGE)
        if not candidates:
            status.model = safe_product(infos[0])
            status.detail = "检测到 8BitDo 设备，但该型号没有可查询电量的厂商 HID 接口"
            return status

        last_error = ""
        for entry in candidates:
            dev = None
            try:
                dev = open_device(entry["path"])
                # Try Ultimate 2 / Ultimate 3C+ read-only queries on the vendor collection.
                for request, parser, label in (
                    (QUERY_ULTIMATE2, parse_ultimate2_answer, "Ultimate 2"),
                    (QUERY_3C, parse_3c_answer, "Ultimate 3C+"),
                ):
                    level = _ask(dev, request, parser)
                    if level is not None:
                        status.model = safe_product(entry) or f"8BitDo {label}"
                        status.percent = level
                        status.charging = None
                        status.online = True
                        status.detail = "2.4G 接收器直读"
                        return status
                last_error = "手柄未响应，可能已关机/休眠，或该 2.4G 固件不提供电量"
            except Exception as exc:
                last_error = str(exc)
            finally:
                close_quietly(dev)

        status.model = safe_product(candidates[0])
        status.error = last_error or "未读取到八位堂手柄电量"
        return status
