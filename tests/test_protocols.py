from __future__ import annotations

import unittest

from wireless_battery.atk import build_query_frame, parse_battery_frame
from wireless_battery.eightbitdo import (
    ANSWER_ULTIMATE2,
    crc16_modbus,
    frame,
    parse_3c_answer,
    parse_ultimate2_answer,
    QUERY_ULTIMATE2,
)
from wireless_battery.flydigi import build_request, parse_info_reply
from wireless_battery.razer import _std_frame, report_kinds


class AtkProtocolTests(unittest.TestCase):
    def test_query_frame(self):
        q = build_query_frame()
        self.assertEqual(len(q), 17)
        self.assertEqual(q.hex(" "), "08 04 00 00 00 00 00 00 00 00 00 00 00 00 00 00 49")

    def test_parse_example_reply(self):
        reply = bytes.fromhex("08 04 00 00 00 02 2D 00 0E 67 00 00 00 00 00 00 A5")
        self.assertEqual(parse_battery_frame(reply), (45, 0x0E67))

    def test_rejects_bad_checksum(self):
        reply = bytearray.fromhex("08 04 00 00 00 02 2D 00 0E 67 00 00 00 00 00 00 A5")
        reply[-1] ^= 1
        self.assertIsNone(parse_battery_frame(reply))


class FlydigiProtocolTests(unittest.TestCase):
    def test_request(self):
        req = build_request()
        self.assertEqual(len(req), 33)
        self.assertEqual(req[:6], bytes([0x00, 0x5A, 0xA5, 0x01, 0x02, 0x03]))

    def test_parse_example_reply(self):
        reply = bytes.fromhex(
            "5AA50101008202000000000545010071540467351700000000000010261F0037"
        )
        percent, charging, device_type, connection, mac = parse_info_reply(reply)
        self.assertEqual(device_type, 130)
        self.assertEqual(connection, 2)
        self.assertEqual(mac, "")
        self.assertEqual(percent, 100)
        self.assertFalse(charging)

    def test_parse_steps_and_status(self):
        raw = bytearray(33)
        raw[0:6] = bytes([0x5A, 0xA5, 0x01, 0x01, 0x00, 130])
        raw[6] = 2
        raw[11] = 0x03  # on battery, level 3/5
        self.assertEqual(parse_info_reply(raw)[:2], (60, False))
        raw[11] = 0x12  # charging, level 2/5
        self.assertEqual(parse_info_reply(raw)[:2], (40, True))
        raw[11] = 0x20  # full
        self.assertEqual(parse_info_reply(raw)[:2], (100, False))
        raw[5] = 0
        self.assertIsNone(parse_info_reply(raw))


class EightBitDoProtocolTests(unittest.TestCase):
    def test_ultimate2_query_and_answer(self):
        self.assertEqual(frame(QUERY_ULTIMATE2).hex(" ").strip(), ("81 04 21 01 00 00 06 " + "00 " * 57).strip())
        raw = bytearray(64)
        raw[:6] = ANSWER_ULTIMATE2
        raw[18] = 87
        self.assertEqual(parse_ultimate2_answer(raw), 87)
        raw[18] = 0
        self.assertIsNone(parse_ultimate2_answer(raw))

    def test_3c_crc_checked_answer(self):
        raw = bytearray(64)
        raw[0] = 0x02
        raw[1] = 0x04
        raw[4] = 0xC0
        raw[6] = 6
        raw[18] = 0x12
        raw[19] = 0x60
        raw[21] = 88
        raw[22] = 0x10
        raw[23] = 0x00
        crc = crc16_modbus(raw[18:24])
        raw[8] = crc & 0xFF
        raw[9] = (crc >> 8) & 0xFF
        self.assertEqual(parse_3c_answer(raw), 88)
        raw[8] ^= 1
        self.assertIsNone(parse_3c_answer(raw))


class RazerProtocolTests(unittest.TestCase):
    def test_standard_frame_checksum(self):
        req = _std_frame(0x1F, 0x80)
        self.assertEqual(len(req), 90)
        self.assertEqual(req[1], 0x1F)
        self.assertEqual(req[5:8], bytes([2, 0x07, 0x80]))
        # Rebuild checksum and compare.
        chk = 0
        for b in req[2:88]:
            chk ^= b
        self.assertEqual(chk, req[88])

    def test_report_kinds_parse(self):
        # Report ID 2, output; Report ID 0, feature.
        desc = bytes([0x85, 0x02, 0x91, 0x01, 0x85, 0x00, 0xB1, 0x01])
        kinds = report_kinds(desc)
        self.assertIn(("out", 2), kinds)
        self.assertIn(("feat", 0), kinds)


if __name__ == "__main__":
    unittest.main()
