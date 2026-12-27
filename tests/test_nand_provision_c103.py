#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Self-contained host unit tests for tools/nand_provision_c103.py (zero binary commits)."""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

import nand_provision_c103  # noqa: E402


def _make_nisi_bytes(entries: list[tuple[int, int]], total_units: int | None = None) -> bytes:
    """Synthesize a minimal valid NISI container in memory."""
    if len(entries) > 4:
        raise ValueError("NISI header supports at most 4 entries in 0x20..0x60")
    max_units = max((start + count for start, count in entries), default=0)
    size_units = max_units if total_units is None else total_units
    buf = bytearray(max(0x60, size_units * 2048))
    buf[0:4] = b"NISI"
    for idx, (start, count) in enumerate(entries):
        struct.pack_into("<II", buf, 0x20 + idx * 0x10, start, count)
    # Put deterministic non-zero payload markers after header for integrity checks
    if len(buf) > 0x60:
        buf[0x60:0x68] = b"LI-PAYLD"
    return bytes(buf)


def _encode_rsp_packet(payload: bytes) -> bytes:
    return b"$" + payload + b"#%02x" % (sum(payload) & 0xFF)


class _FakeSocket:
    """Deterministic in-memory socket for testing Rsp framing without loopback races."""

    def __init__(self, rx_chunks: list[bytes]) -> None:
        self._rx = list(rx_chunks)
        self.sent: list[bytes] = []

    def sendall(self, data: bytes) -> None:
        self.sent.append(data)

    def recv(self, n: int) -> bytes:
        if not self._rx:
            return b""
        chunk = self._rx.pop(0)
        if len(chunk) > n:
            self._rx.insert(0, chunk[n:])
            return chunk[:n]
        return chunk


class TestNandProvisionC103(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

        self.qemu_path = self.root / "qemu-system-aarch64"
        self.qemu_path.write_text("#!/bin/sh\n", encoding="utf-8")

        self.eg_bytes = b"\x11\x22\x33\x44" * 64
        self.eg_path = self.root / "eg2295_0103d0.bi"
        self.eg_path.write_bytes(self.eg_bytes)

        self.ex_path = self.root / "ex2295_010300.bi"
        self.ex_path.write_bytes(b"\x55" * 64)

        self.loader_path = self.root / "loader.bin"
        self.loader_path.write_bytes(b"\x66" * 64)

        self.snor_user_path = self.root / "snor_user.bin"
        self.snor_user_path.write_bytes(b"\x77" * 64)

        self.li_bytes = _make_nisi_bytes([(0, 1), (1, 2), (2, 3)])  # max end = 5 units
        self.li_path = self.root / "li2295_0103d0.bi"
        self.li_path.write_bytes(self.li_bytes)

        self.nand_path = self.root / "nand.img"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _base_argv(self, **overrides: str) -> list[str]:
        args = {
            "qemu": str(self.qemu_path),
            "eg": str(self.eg_path),
            "ex": str(self.ex_path),
            "loader": str(self.loader_path),
            "snor-user": str(self.snor_user_path),
            "li": str(self.li_path),
            "nand": str(self.nand_path),
        }
        args.update(overrides)
        argv = ["nand_provision_c103.py"]
        for key, value in args.items():
            argv.extend([f"--{key}", value])
        return argv

    def test_constants_and_sha256(self) -> None:
        self.assertEqual(nand_provision_c103.BREAK, 0x40D6D434)
        self.assertEqual(nand_provision_c103.WRITE, 0x411531F8)
        self.assertEqual(nand_provision_c103.LI_ADDR, 0xA07800000)

        sample = self.root / "sample.bin"
        payload = b"z502-c103-nand-test" * 1024
        sample.write_bytes(payload)
        self.assertEqual(
            nand_provision_c103.sha256(str(sample)),
            hashlib.sha256(payload).hexdigest(),
        )

    def test_cli_missing_required_args_exits(self) -> None:
        stderr = io.StringIO()
        with mock.patch.object(sys, "argv", ["nand_provision_c103.py", "--qemu", "q"]):
            with contextlib.redirect_stderr(stderr):
                with self.assertRaises(SystemExit) as ctx:
                    nand_provision_c103.main()
        self.assertEqual(ctx.exception.code, 2)
        self.assertIn("required", stderr.getvalue())

    def test_missing_li_file_raises_file_not_found(self) -> None:
        missing_li = self.root / "does_not_exist.bi"
        argv = self._base_argv(li=str(missing_li))
        with mock.patch.object(sys, "argv", argv):
            with mock.patch.object(nand_provision_c103.subprocess, "Popen") as popen:
                with self.assertRaises(FileNotFoundError):
                    nand_provision_c103.main()
        popen.assert_not_called()

    def test_non_nisi_magic_rejected(self) -> None:
        bad_li = self.root / "bad_magic.bi"
        bad_li.write_bytes(b"NOPE" + b"\x00" * 2048)
        argv = self._base_argv(li=str(bad_li))
        with mock.patch.object(sys, "argv", argv):
            with mock.patch.object(nand_provision_c103.subprocess, "Popen") as popen:
                with self.assertRaises(SystemExit) as ctx:
                    nand_provision_c103.main()
        self.assertIn("not a NISI container", str(ctx.exception))
        popen.assert_not_called()

    def test_truncated_nisi_header_raises_struct_error(self) -> None:
        trunc_li = self.root / "truncated.bi"
        trunc_li.write_bytes(b"NISI" + b"\x00" * 0x20)  # shorter than 0x60
        argv = self._base_argv(li=str(trunc_li))
        with mock.patch.object(sys, "argv", argv):
            with mock.patch.object(nand_provision_c103.subprocess, "Popen") as popen:
                with self.assertRaises(struct.error):
                    nand_provision_c103.main()
        popen.assert_not_called()

    def test_nisi_units_exceeding_file_length_rejected(self) -> None:
        # Table claims 4 units (8192 bytes) but file is only 2 units (4096 bytes).
        short_li = self.root / "short_payload.bi"
        short_li.write_bytes(_make_nisi_bytes([(0, 4)], total_units=2))
        argv = self._base_argv(li=str(short_li))
        with mock.patch.object(sys, "argv", argv):
            with mock.patch.object(nand_provision_c103.subprocess, "Popen") as popen:
                with self.assertRaises(SystemExit) as ctx:
                    nand_provision_c103.main()
        self.assertIn("NISI table says 4 units", str(ctx.exception))
        popen.assert_not_called()

    def test_nisi_units_at_or_above_0x10000_rejected(self) -> None:
        huge_li = self.root / "huge_units.bi"
        # Header claims 0x10000 units; even a small file hits the units bound check.
        huge_li.write_bytes(_make_nisi_bytes([(0xFFFF, 1)], total_units=1))
        argv = self._base_argv(li=str(huge_li))
        with mock.patch.object(sys, "argv", argv):
            with mock.patch.object(nand_provision_c103.subprocess, "Popen") as popen:
                with self.assertRaises(SystemExit) as ctx:
                    nand_provision_c103.main()
        self.assertIn("NISI table says 65536 units", str(ctx.exception))
        popen.assert_not_called()

    def test_existing_nand_file_refuses_overwrite(self) -> None:
        sentinel = b"EXISTING-NAND-CONTENT"
        self.nand_path.write_bytes(sentinel)
        argv = self._base_argv()
        with mock.patch.object(sys, "argv", argv):
            with mock.patch.object(nand_provision_c103.subprocess, "Popen") as popen:
                with self.assertRaises(SystemExit) as ctx:
                    nand_provision_c103.main()
        self.assertIn("provisioning starts from an erased chip", str(ctx.exception))
        self.assertEqual(self.nand_path.read_bytes(), sentinel)
        popen.assert_not_called()

    def test_main_happy_path_provisions_and_writes_metadata(self) -> None:
        nand_bytes = b"PROVISIONED-NAND-IMAGE" * 32
        initial_sp = 0x40FF0000
        regs_before = [0] * 34
        regs_before[31] = initial_sp
        regs_after = [0] * 34
        regs_after[0] = 0x123400000000  # low 32 bits == 0 (success)
        regs_after[31] = initial_sp

        fake_proc = mock.MagicMock()

        def fake_popen(cmd, stdout=None, stderr=None):
            # Simulate QEMU creating the persistent NAND backing file.
            self.nand_path.write_bytes(nand_bytes)
            return fake_proc

        fake_rsp = mock.MagicMock()
        fake_rsp.run_to.side_effect = ["p1.1", "p1.1"]
        fake_rsp.mem.return_value = self.li_bytes[:0x60]
        fake_rsp.regs.side_effect = [regs_before, regs_after, regs_after]

        argv = self._base_argv() + ["--port", "45678", "--settle", "0.25"]
        stdout = io.StringIO()
        with mock.patch.object(sys, "argv", argv):
            with mock.patch.object(nand_provision_c103.subprocess, "Popen", side_effect=fake_popen) as popen:
                with mock.patch.object(nand_provision_c103, "Rsp", return_value=fake_rsp) as rsp_cls:
                    with mock.patch.object(nand_provision_c103.time, "sleep") as sleep_mock:
                        with contextlib.redirect_stdout(stdout):
                            nand_provision_c103.main()

        # Verify QEMU invocation arguments
        popen.assert_called_once()
        qemu_cmd = popen.call_args.args[0]
        self.assertEqual(qemu_cmd[0], str(self.qemu_path))
        self.assertIn(
            f"nikon-z502-c103,mcu-image={self.ex_path},loader={self.loader_path},"
            f"snor-user={self.snor_user_path},nand={self.nand_path}",
            qemu_cmd,
        )
        self.assertIn(f"loader,file={self.li_path},addr=0xa07800000,force-raw=on", qemu_cmd)
        self.assertIn("tcp:127.0.0.1:45678", qemu_cmd)
        self.assertIn("-S", qemu_cmd)

        # Verify GDB RSP orchestration
        rsp_cls.assert_called_once_with(45678)
        fake_rsp.cmd.assert_any_call(b"qSupported:multiprocess+")
        fake_rsp.cmd.assert_any_call(b"?")
        self.assertEqual(
            fake_rsp.run_to.call_args_list,
            [mock.call(nand_provision_c103.BREAK), mock.call(nand_provision_c103.BREAK)],
        )
        fake_rsp.mem.assert_called_once_with(nand_provision_c103.LI_ADDR, 0x60)
        self.assertEqual(
            fake_rsp.setreg.call_args_list,
            [
                mock.call(0, 0),
                mock.call(1, 5),  # max(0+1, 1+2, 2+3) == 5
                mock.call(2, nand_provision_c103.LI_ADDR),
                mock.call(30, nand_provision_c103.BREAK),
                mock.call(32, nand_provision_c103.WRITE),
            ],
        )
        fake_rsp.send.assert_called_once_with(b"c")
        sleep_mock.assert_called_once_with(0.25)

        # Verify QEMU teardown and log creation
        fake_proc.terminate.assert_called_once_with()
        fake_proc.wait.assert_called_once_with()
        self.assertTrue((self.root / "nand.img.qemu.log").exists())

        # Verify JSON metadata file and hashes
        meta_path = Path(str(self.nand_path) + ".json")
        self.assertTrue(meta_path.exists())
        rec = json.loads(meta_path.read_text(encoding="utf-8"))
        self.assertEqual(rec["nand"], str(self.nand_path))
        self.assertEqual(rec["nand_sha256"], hashlib.sha256(nand_bytes).hexdigest())
        self.assertEqual(rec["li"], str(self.li_path))
        self.assertEqual(rec["li_sha256"], hashlib.sha256(self.li_bytes).hexdigest())
        self.assertEqual(rec["units"], 5)
        self.assertEqual(rec["eg_sha256"], hashlib.sha256(self.eg_bytes).hexdigest())
        self.assertEqual(
            rec["tool_sha256"],
            nand_provision_c103.sha256(nand_provision_c103.__file__),
        )
        self.assertIn("0x411531f8", rec["how"])
        self.assertIn("intact", stdout.getvalue())

    def test_main_aborts_when_li_header_overwritten_and_cleans_up(self) -> None:
        fake_proc = mock.MagicMock()
        fake_rsp = mock.MagicMock()
        fake_rsp.run_to.return_value = "1"
        fake_rsp.mem.return_value = b"\x00" * 0x60  # mismatch vs li[:0x60]

        stdout = io.StringIO()
        with mock.patch.object(sys, "argv", self._base_argv()):
            with mock.patch.object(nand_provision_c103.subprocess, "Popen", return_value=fake_proc):
                with mock.patch.object(nand_provision_c103, "Rsp", return_value=fake_rsp):
                    with contextlib.redirect_stdout(stdout):
                        with self.assertRaises(SystemExit) as ctx:
                            nand_provision_c103.main()

        self.assertIn("li copy was overwritten", str(ctx.exception))
        self.assertIn("CHANGED", stdout.getvalue())
        fake_rsp.setreg.assert_not_called()
        fake_proc.terminate.assert_called_once_with()
        fake_proc.wait.assert_called_once_with()
        self.assertFalse(Path(str(self.nand_path) + ".json").exists())

    def test_main_aborts_when_store_refuses_write_and_cleans_up(self) -> None:
        fake_proc = mock.MagicMock()
        fake_rsp = mock.MagicMock()
        fake_rsp.run_to.side_effect = ["1", "1"]
        fake_rsp.mem.return_value = self.li_bytes[:0x60]
        regs_before = [0] * 34
        regs_after = [0] * 34
        regs_after[0] = 0xFFFFFFFF  # non-zero error return
        fake_rsp.regs.side_effect = [regs_before, regs_after]

        stdout = io.StringIO()
        with mock.patch.object(sys, "argv", self._base_argv()):
            with mock.patch.object(nand_provision_c103.subprocess, "Popen", return_value=fake_proc):
                with mock.patch.object(nand_provision_c103, "Rsp", return_value=fake_rsp):
                    with contextlib.redirect_stdout(stdout):
                        with self.assertRaises(SystemExit) as ctx:
                            nand_provision_c103.main()

        self.assertIn("store refused the write", str(ctx.exception))
        fake_proc.terminate.assert_called_once_with()
        fake_proc.wait.assert_called_once_with()

    def test_main_aborts_when_stack_pointer_moves_and_cleans_up(self) -> None:
        fake_proc = mock.MagicMock()
        fake_rsp = mock.MagicMock()
        fake_rsp.run_to.side_effect = ["1", "1"]
        fake_rsp.mem.return_value = self.li_bytes[:0x60]
        regs_before = [0] * 34
        regs_before[31] = 0x40FF0000
        regs_after = [0] * 34
        regs_after[0] = 0
        regs_after[31] = 0x40FEFFF0  # SP shifted by 16 bytes
        fake_rsp.regs.side_effect = [regs_before, regs_after, regs_after]

        stdout = io.StringIO()
        with mock.patch.object(sys, "argv", self._base_argv()):
            with mock.patch.object(nand_provision_c103.subprocess, "Popen", return_value=fake_proc):
                with mock.patch.object(nand_provision_c103, "Rsp", return_value=fake_rsp):
                    with contextlib.redirect_stdout(stdout):
                        with self.assertRaises(AssertionError) as ctx:
                            nand_provision_c103.main()

        self.assertIn("stack pointer moved", str(ctx.exception))
        fake_proc.terminate.assert_called_once_with()
        fake_proc.wait.assert_called_once_with()

    def test_rsp_init_retries_and_exits_on_exhaustion(self) -> None:
        fake_sock = _FakeSocket([])
        with mock.patch.object(
            nand_provision_c103.socket,
            "create_connection",
            side_effect=[OSError("refused"), OSError("refused"), fake_sock],
        ) as conn:
            with mock.patch.object(nand_provision_c103.time, "sleep") as sleep_mock:
                rsp = nand_provision_c103.Rsp(41234)
        self.assertIs(rsp.s, fake_sock)
        self.assertEqual(conn.call_count, 3)
        self.assertEqual(sleep_mock.call_count, 2)

        with mock.patch.object(
            nand_provision_c103.socket,
            "create_connection",
            side_effect=OSError("refused"),
        ) as conn_fail:
            with mock.patch.object(nand_provision_c103.time, "sleep") as sleep_fail:
                with self.assertRaises(SystemExit) as ctx:
                    nand_provision_c103.Rsp(41235)
        self.assertEqual(str(ctx.exception), "no gdbstub on port 41235")
        self.assertEqual(conn_fail.call_count, 100)
        self.assertEqual(sleep_fail.call_count, 100)

    def test_rsp_send_recv_regs_setreg_mem_and_run_to(self) -> None:
        # Build a 34-register response where reg[i] == i * 0x100 + 1
        expected_regs = [i * 0x100 + 1 for i in range(34)]
        g_payload = "".join(v.to_bytes(8, "little").hex() for v in expected_regs).encode()

        # Fragmented recv packets + ACKs for send()
        rx = [
            b"-+",  # send(b"g") skips '-' and accepts '+'
            _encode_rsp_packet(g_payload)[:20],
            _encode_rsp_packet(g_payload)[20:],
            b"+", _encode_rsp_packet(b"OK"),       # setreg ok
            b"+", _encode_rsp_packet(b"E01"),      # setreg error
            b"+", _encode_rsp_packet(b"deadbeef"), # mem ok
            b"+", _encode_rsp_packet(b"E14"),      # mem error -> None
            b"+", _encode_rsp_packet(b"OK"),       # run_to Z0
            b"+",                                  # run_to c
            _encode_rsp_packet(b"T05thread:p1.2;"),# stop reply with thread
            b"+", _encode_rsp_packet(b"OK"),       # run_to z0
            b"+", _encode_rsp_packet(b"OK"),       # run_to Hg
            b"+", _encode_rsp_packet(b"OK"),       # second run_to Z0
            b"+",                                  # second run_to c
            _encode_rsp_packet(b"S05"),            # stop reply without thread
            b"+", _encode_rsp_packet(b"OK"),       # second run_to z0
        ]
        fake_sock = _FakeSocket(rx)
        with mock.patch.object(
            nand_provision_c103.socket, "create_connection", return_value=fake_sock
        ):
            rsp = nand_provision_c103.Rsp(41234)

        self.assertEqual(rsp.regs(), expected_regs)
        rsp.setreg(2, 0xA07800000)
        with self.assertRaises(SystemExit) as ctx:
            rsp.setreg(32, 0x411531F8)
        self.assertIn("cannot set register 32", str(ctx.exception))

        self.assertEqual(rsp.mem(0x1000, 4), bytes.fromhex("deadbeef"))
        self.assertIsNone(rsp.mem(0x2000, 4))

        self.assertEqual(rsp.run_to(0x40D6D434), "p1.2")
        self.assertEqual(rsp.run_to(0x40D6D434), "?")

        # Verify checksummed commands sent over wire
        self.assertIn(_encode_rsp_packet(b"Hgp1.2"), fake_sock.sent)
        self.assertIn(_encode_rsp_packet(b"Z0,40d6d434,4"), fake_sock.sent)
        self.assertIn(_encode_rsp_packet(b"z0,40d6d434,4"), fake_sock.sent)

    def test_rsp_eof_raises_eof_error(self) -> None:
        with mock.patch.object(
            nand_provision_c103.socket, "create_connection", return_value=_FakeSocket([])
        ):
            rsp_send_eof = nand_provision_c103.Rsp(41234)
        with self.assertRaises(EOFError):
            rsp_send_eof.send(b"?")

        with mock.patch.object(
            nand_provision_c103.socket, "create_connection", return_value=_FakeSocket([b"$partial"])
        ):
            rsp_recv_eof = nand_provision_c103.Rsp(41234)
        with self.assertRaises(EOFError):
            rsp_recv_eof.recv()


if __name__ == "__main__":
    unittest.main()
