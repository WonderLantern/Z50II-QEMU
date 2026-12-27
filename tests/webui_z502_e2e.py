#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Exercise the Z50II WebUI against the native DX Live View HUD in WSL."""

import argparse
from contextlib import contextmanager
from hashlib import sha256
from http.client import HTTPConnection, HTTPException
import json
import math
from pathlib import Path
import shutil
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory, mkdtemp
from threading import Thread
import time
import zlib

from inputs_z502 import SETUP_MENU
from smoke_z502 import QEMU, ROOT, SMP, command, verified_images
from live_view_z502 import (HEIGHT, PPM_HEADER, WIDTH, check_board_log, dx_options,
                            is_shooting_hud, make_dx_fixture, reject_error_frame)

sys.path.insert(0, str(ROOT))
from z502_webui.server import create_server  # noqa: E402


PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
GEOMETRY = (WIDTH, HEIGHT)
FRAME_POLL = 0.4  # Longer than the WebUI's frame cache interval.


def request(port, endpoint, body=None):
    connection = HTTPConnection("127.0.0.1", port, timeout=5)
    path = f"/api/{endpoint}"
    method = "GET" if body is None else "POST"
    try:
        if body is None:
            connection.request(method, path)
        else:
            connection.request(method, path, json.dumps(body),
                               {"Content-Type": "application/json"})
        response = connection.getresponse()
        payload = response.read()
        if response.status != 200:
            raise RuntimeError(f"{method} {path} returned HTTP {response.status}: "
                               f"{payload[:300].decode(errors='replace')}")
        mime = "image/png" if endpoint == "frame" else "application/json"
        if response.headers.get_content_type() != mime:
            raise RuntimeError(f"{method} {path} did not return {mime}")
        return payload if endpoint == "frame" else json.loads(payload)
    finally:
        connection.close()


def frame_ppm(png):
    """Validate the WebUI's RGB/zero-filter PNG and compare its pixels as PPM."""
    if not png.startswith(PNG_SIGNATURE):
        raise ValueError("Invalid PNG signature")

    offset = len(PNG_SIGNATURE)
    compressed = bytearray()
    size = None
    while offset + 12 <= len(png):
        length, kind = struct.unpack_from(">I4s", png, offset)
        end = offset + 12 + length
        if end > len(png):
            raise ValueError(f"Truncated PNG chunk {kind!r}")
        payload = png[offset + 8:end - 4]
        crc, = struct.unpack_from(">I", png, end - 4)
        if zlib.crc32(kind + payload) != crc:
            raise ValueError(f"Invalid PNG checksum for {kind!r}")
        if kind == b"IHDR":
            width, height, depth, color, compression, filtering, interlace = (
                struct.unpack(">IIBBBBB", payload)
            )
            size = (width, height)
            if size != GEOMETRY or (depth, color, compression, filtering, interlace) != (8, 2, 0, 0, 0):
                raise ValueError(f"Expected a 720x480 RGB PNG, got {size}, depth={depth}, color={color}")
        elif kind == b"IDAT":
            compressed.extend(payload)
        elif kind == b"IEND" and end == len(png) and not payload:
            break
        offset = end
    else:
        raise ValueError("Missing PNG end chunk")
    if size is None or not compressed:
        raise ValueError("Missing PNG header or pixel data")

    width, height = size
    scanlines = zlib.decompress(compressed)
    stride = 1 + width * 3
    if len(scanlines) != stride * height or any(scanlines[::stride]):
        raise ValueError("Invalid unfiltered RGB scanlines")
    return PPM_HEADER + b"".join(scanlines[start + 1:start + stride]
                                 for start in range(0, len(scanlines), stride))


def check_reply(port, endpoint, body, expected):
    reply = request(port, endpoint, body)
    if reply != expected:
        raise RuntimeError(f"{endpoint} {body}: expected {expected}, got {reply}")


def wait_running(port, proc, timeout):
    deadline = time.monotonic() + timeout
    while True:
        if proc.poll() is not None:
            raise RuntimeError(f"QEMU exited before WebUI connected (exit={proc.returncode})")
        status = request(port, "status")
        if status.get("mode") == "qmp" and (status.get("qemu") or {}).get("running") is True:
            stats = status.get("capture_stats")
            if not isinstance(stats, dict) or set(stats) != {
                    "d980_frames", "he_jobs", "he_acks", "jpeg_jobs"}:
                raise RuntimeError(f"/api/status missing capture_stats: {stats!r}")
            print(f"PASS GET /api/status live QEMU at 127.0.0.1:{port} "
                  f"capture_stats={stats}", flush=True)
            return
        if time.monotonic() >= deadline:
            raise RuntimeError(f"WebUI did not see running QEMU: {status}")
        time.sleep(0.25)


def wait_frame(port, dest, description, matches, timeout, samples=1):
    deadline = time.monotonic() + timeout
    seen = set()
    consecutive = 0
    while time.monotonic() < deadline:
        png = request(port, "frame")
        dest.write_bytes(png)
        ppm = frame_ppm(png)
        signature = sha256(ppm).hexdigest()
        seen.add(signature[:12])
        reject_error_frame(ppm, signature, description)
        consecutive = consecutive + 1 if matches(signature) else 0
        if consecutive == samples:
            print(f"PASS {description}, 720x480 RGB SHA-256 (PPM) {signature}", flush=True)
            return
        time.sleep(FRAME_POLL)
    raise RuntimeError(f"{description}: timed out; frame hashes {sorted(seen)}")


@contextmanager
def pressed_key(port, key):
    try:
        check_reply(port, "key", {"key": key, "action": "press"}, {"held": [key]})
        yield
    finally:
        check_reply(port, "key", {"key": key, "action": "release"}, {"held": []})


def check_camera(port, run, timeout):
    wait_frame(port, run / "released.png", "Err-free DX Live View + shooting HUD",
               is_shooting_hud, timeout, samples=3)

    with pressed_key(port, "menu"):
        time.sleep(1)
    wait_frame(port, run / "menu.png", "menu opened native Setup Menu after release",
               lambda signature: signature == SETUP_MENU, timeout, samples=3)

    try:
        check_reply(port, "touch", {"action": "tap", "x": 360, "y": 240}, {"action": "tap"})
    finally:
        check_reply(port, "touch", {"action": "release"}, {"action": "release"})
    time.sleep(FRAME_POLL)
    try:
        check_reply(port, "eye", {"position": "near"}, {"position": "near"})
        time.sleep(FRAME_POLL)
    finally:
        check_reply(port, "eye", {"position": "far"}, {"position": "far"})
    time.sleep(FRAME_POLL)
    status = request(port, "status")
    if not (status.get("qemu") or {}).get("running"):
        raise RuntimeError(f"QEMU stopped after touch or eye input: {status}")
    print("PASS HTTP 200 for touch tap/release and eye near/far", flush=True)


def stop_qemu(proc):
    if proc.poll() is None:
        # The WebUI has no quit endpoint. QEMU handles SIGTERM and exits normally.
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            raise RuntimeError("QEMU failed to shut down within 10 seconds")


def run_test(seed, run, timeout):
    machine, bios = verified_images()
    with TemporaryDirectory(dir=run) as scratch, TemporaryDirectory() as socket_dir:
        scratch = Path(scratch)
        nand = scratch / "nand.img"
        shutil.copyfile(seed, nand)
        address = Path(socket_dir) / "qmp.sock"
        machine = ",".join((machine, *dx_options(make_dx_fixture(scratch)),
                            "nand=" + str(nand).replace(",", ",,")))
        args = command(machine, SMP, "-bios", bios, "-no-reboot")
        args.remove("-S")  # Boot without a test-side QMP 'cont'.
        args[args.index("-qmp") + 1] = f"unix:{address},server=on,wait=off"

        log_path = run / "qemu.log"
        with log_path.open("wb") as log, subprocess.Popen(
            args, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
        ) as proc:
            try:
                with create_server("127.0.0.1", 0, str(address)) as server:
                    thread = Thread(target=server.serve_forever)
                    thread.start()
                    try:
                        wait_running(server.server_port, proc, timeout)
                        check_camera(server.server_port, run, timeout)
                    finally:
                        server.shutdown()
                        thread.join()
                print("WebUI stopped cleanly", flush=True)
            finally:
                stop_qemu(proc)
        if proc.returncode != 0:
            raise RuntimeError(f"QEMU exit={proc.returncode}")
        print("QEMU exit=0", flush=True)
        check_board_log(log_path)


def check_offline_contract():
    """Mock-only checks (no QEMU): capture_stats, SD kind/pairing and traversal guard."""
    import tempfile
    from http.client import HTTPConnection

    server = create_server("127.0.0.1", 0, dry_run=True)
    thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
    thread.start()
    port = server.server_port

    def get(path):
        connection = HTTPConnection("127.0.0.1", port, timeout=4)
        try:
            connection.request("GET", path)
            response = connection.getresponse()
            return response.status, response.headers, response.read()
        finally:
            connection.close()

    try:
        status = request(port, "status")
        stats = status.get("capture_stats") or {}
        if set(stats) != {"d980_frames", "he_jobs", "he_acks", "jpeg_jobs"}:
            raise RuntimeError(f"dry-run capture_stats missing: {stats!r}")
        code, _, payload = get("/api/sd/list")
        manifest = json.loads(payload)
        if code != 200 or manifest["files"][0].get("kind") != "jpg":
            raise RuntimeError(f"dry-run SD classification failed: {manifest!r}")
        for field in ("size", "paired"):
            if field not in manifest["files"][0]:
                raise RuntimeError(f"dry-run SD row missing {field}: {manifest['files'][0]!r}")
        code, _, payload = get("/api/sd/file/DCIM/100NZ502/DSC_0001.JPG")
        if code != 200 or len(payload) == 0:
            raise RuntimeError(f"dry-run single-file download failed: {code}")
        for bad in ("../config.json", "DCIM/../../config.json", "config.json"):
            code, _, payload = get("/api/sd/file/" + bad)
            if code not in (400, 404):
                raise RuntimeError(f"traversal path {bad!r} accepted: {code}")
        print("PASS offline contract: capture_stats, SD kind/size/paired, traversal guard", flush=True)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(3)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nand-seed", type=Path, default=ROOT / ".local/m0-6/nand_prov.img",
                        help="local M0-6 stock LI NAND fixture to copy")
    parser.add_argument("--timeout", type=float, default=45, help="seconds per checkpoint")
    parser.add_argument("--contract-only", action="store_true",
                        help="run the mock-only capture_stats/SD contract checks and exit")
    args = parser.parse_args()
    if args.contract_only:
        try:
            check_offline_contract()
        except (OSError, RuntimeError, ValueError) as error:
            parser.exit(1, f"FAIL {error}\n")
        return
    if sys.platform != "linux":
        parser.error("run under Linux or WSL (wsl.exe --exec python3 tests/webui_z502_e2e.py)")
    if not QEMU.is_file() or not args.nand_seed.is_file():
        parser.error(f"build {QEMU} and supply the local NAND seed ({args.nand_seed})")
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("--timeout must be finite and positive")
    runs = ROOT / ".local/runs/m6-1b"
    runs.mkdir(parents=True, exist_ok=True)
    run = Path(mkdtemp(prefix="webui-", dir=runs))
    try:
        run_test(args.nand_seed, run, args.timeout)
    except (OSError, RuntimeError, ValueError, HTTPException, struct.error, zlib.error) as error:
        parser.exit(1, f"FAIL {error}\nLocal evidence: {run}\n")
    print(f"Local evidence: {run}")


if __name__ == "__main__":
    main()
