# SPDX-License-Identifier: GPL-2.0-or-later
"""Host-only regressions for M1-2 frame evidence."""

import unittest

from handshake_z502 import check_boot, check_frames


class TestFrames(unittest.TestCase):
    def test_boot_order_and_guards(self):
        request = ("Z502_FRAME dir=EG->EX bytes=256 spi=1 sio=0 family=1 route=1 "
                   "kind=1 len=28 count=1 index=1 sum=ok")
        reply = ("Z502_FRAME dir=EX->EG bytes=256 spi=4 sio=1 family=1 route=1 "
                 "kind=2 len=28 count=1 index=1 sum=ok")
        pins = ["PB14 -> EXPEED port 3 bit 2 = 1", "PE3 -> EXPEED port 3 bit 3 = 1",
                "PD12 -> EXPEED port 4 bit 3 = 1"]
        link = "EXPEED port 4 bit 7 -> PG6 = 1"
        start = [pins[0], request, pins[2], pins[1]]
        good = start + [reply, link]
        self.assertEqual(check_boot(good), ("1:0", "4:1"))
        for bad in (good[1:], pins + [reply, request, link], start + [link, reply],
                    pins + [request, reply, link], start + [reply.replace("28", "18"), link],
                    good + ["[SYNTH]"], good + ["SYSRESETREQ completed"],
                    good + ["-- stopping"]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                check_boot(bad)

    def test_reject_bad_frames(self):
        valid = ("Z502_FRAME dir=EX->EG bytes=256 spi=1 sio=0 family=4 route=2 "
                 "kind=3 len=112 count=1 index=1 sum=ok")
        for old, new in (("256", "128"), ("spi=1", "spi=2"), ("112", "241"),
                         ("112", "0"), ("index=1", "index=0"), ("index=1", "index=2"),
                         ("family=4", "family=0"), ("ok", "BAD")):
            with self.subTest(change=new), self.assertRaises(ValueError):
                check_frames([valid.replace(old, new)], ["1:0"])

    def test_only_complete_transport_events_count(self):
        line = ("Z502_FRAME dir=EG->EX bytes=256 spi=1 sio=0 family=1 route=3 "
                "kind=10 len=1 count=1 index=1 sum=ok")
        self.assertEqual(check_frames(["Z63_MCU_LINK: clocking", line, line], ["1:0"]),
                         {"EG->EX": 2, "EX->EG": 0})
        self.assertEqual(check_frames([line, line.replace("EG->EX", "EX->EG")], ["1:0"]),
                         {"EG->EX": 1, "EX->EG": 1})
