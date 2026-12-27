# SPDX-License-Identifier: GPL-2.0-or-later
"""Shared synthetic DX input, QMP runner, and scanout checks for Z50II live tests."""

import hashlib
import json
from pathlib import Path
import re
import shutil
import socket
import subprocess
import tempfile
import time

from smoke_z502 import RELEASED_PINS, SMP, command, verified_images

# smoke_z502 adds tools/ to sys.path.
from make_dx_bayer import DX_HEIGHT, DX_WIDTH, SAMPLE_BITS, write_frame  # noqa: E402


WIDTH, HEIGHT = 720, 480
PPM_HEADER = b"P6\n720 480\n255\n"
QOM = {"path": "/machine"}
# Default no-card HUD after metering starts, with both ISO AUTO blink phases.
HUD_FRAMES = frozenset({
    "0572556e63bddd4e1f57e00cce1b77b42d102c47acf13750976c3c7c93365fc8",
    "f45a1a64ca52e783d5ef5b25b5ba11e9ca9af5895a90d2f417d9c647f3b7fbfc",
})
ERR_PREFIXES = ("84adbe84e6da", "1a5a1a84d29c", "e1d3914e5da9", "55c89db328d7")
# Dialog crops keep the error check independent of the HUD and status icons.
ERR_DIALOGS = frozenset({
    "92e754379069f852504e0b1ec429ea63f37973c53350aaffb66de732405f5a55",
    "09b025fce9cbe09935753dbb560d89f227314f5ccc67142d9b93c2d795d3ef0d",
})
LOW_BATTERY = "d29dd2e24fbc2cafdbf54fcbb163d2433f90ae6a731899abb02037dfbd8c9e1b"
LOG_CHECKS = {
    "NACK bank 0": r"\bbank\s*0\b[^\n]*0x38\b[^\n]*\bNACK\b",
    "NACK bank 3": r"\bbank\s*3\b[^\n]*0x38\b[^\n]*\bNACK\b",
    "UNMODELLED": r"\bunmodell?ed\b",
    "Z63_STOP": r"\bZ63_STOP\b",
}
IDLE_GROUP_STROBE = re.compile(r"^Z9_1508_GROUP group=[01] bitmap=0 \(unmodeled output\)$",
                               re.M)


class Monitor:
    def __init__(self, sock):
        self.sock = sock
        self.replies = sock.makefile("rb")
        self.sequence = 0

    def request(self, action, **arguments):
        self.sequence += 1
        request = {"execute": action, "arguments": arguments, "id": self.sequence}
        self.sock.sendall(json.dumps(request).encode("ascii") + b"\n")
        for line in self.replies:
            reply = json.loads(line)
            if reply.get("id") == self.sequence:
                if "error" in reply:
                    raise ValueError(f"{action}: {reply['error']['desc']}")
                return reply["return"]
        raise RuntimeError(f"QMP disconnected during {action}")

    def get(self, name):
        return self.request("qom-get", **QOM, property=name)

    def keys(self, value):
        self.request("qom-set", **QOM, property="mcu-keys", value=value)
        if self.get("mcu-keys") != value:
            raise RuntimeError(f"mcu-keys did not retain {value!r}")

    def screendump(self, dest):
        status = self.request("query-status")
        if not status["running"]:
            raise RuntimeError(f"guest stopped: {status['status']}")
        self.request("screendump", filename=str(dest), format="ppm")
        return dest.read_bytes()

    def frame(self, dest):
        return hashlib.sha256(self.screendump(dest)).hexdigest()


def make_dx_fixture(scratch):
    frame = scratch / "dx-bars.nz9raw1"
    write_frame(frame, pattern="bars", framed=True)
    return frame


def dx_options(frame):
    return "z9-capture=on", "z9-capture-raw=" + str(frame).replace(",", ",,")


def check_dx_source(monitor, frame):
    source = json.loads(monitor.request("qom-get", path="/machine/z9lab",
                                        property="statistics-state"))
    with frame.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if (not source["enabled"] or not source["dx_sensor"]
            or (source["source_width"], source["source_height"], source["source_bits"],
                source["source_samples"], source["source_sha256"])
            != (DX_WIDTH, DX_HEIGHT, SAMPLE_BITS, DX_WIDTH * DX_HEIGHT, digest)):
        raise RuntimeError("QEMU did not load the generated DX Bayer frame")
    print(f"PASS DX {DX_WIDTH}x{DX_HEIGHT} RGGB{SAMPLE_BITS} source sha256={digest}", flush=True)


def reject_error_frame(ppm, digest, description):
    pixels = ppm_pixels(ppm)
    if digest.startswith(ERR_PREFIXES) or (pixels and hashlib.sha256(
            crop(pixels, 130, 120, 460, 220)).hexdigest() in ERR_DIALOGS):
        raise RuntimeError(f"{description}: displayed Err ({digest})")
    if digest == LOW_BATTERY:
        raise RuntimeError(f"{description}: displayed the recharge-battery prompt ({digest})")


def is_shooting_hud(digest):
    return digest in HUD_FRAMES


def crop(pixels, x, y, width, height):
    return b"".join(pixels[(row * WIDTH + x) * 3:(row * WIDTH + x + width) * 3]
                    for row in range(y, y + height))


def ppm_pixels(data):
    if data.startswith(PPM_HEADER) and len(data) == len(PPM_HEADER) + WIDTH * HEIGHT * 3:
        return data[len(PPM_HEADER):]
    return b""


def hud_signature(pixels):
    # Exclude the scanout edge and bottom status strip, which can blink.
    return hashlib.sha256(crop(pixels, 4, 4, 712, 401)).hexdigest()


def preview_pixels(pixels):
    return crop(pixels, 180, 120, 360, 200)


def wait_frame(monitor, path, description, matches, timeout, samples=1, *, frame_key=None):
    deadline = time.monotonic() + timeout
    seen = set()
    consecutive = 0
    while time.monotonic() < deadline:
        ppm = monitor.screendump(path)
        signature = hashlib.sha256(ppm).hexdigest()
        seen.add(signature[:12])
        reject_error_frame(ppm, signature, description)
        pixels = ppm_pixels(ppm) if frame_key else None
        if matches(signature if frame_key is None else frame_key(pixels)):
            consecutive += 1
            if consecutive >= samples:
                print(f"PASS {description}: {signature}", flush=True)
                return signature
        else:
            consecutive = 0
        time.sleep(0.4)
    raise RuntimeError(f"{description}: timed out; QMP frame hashes {sorted(seen)}")


def boot_to_hud(monitor, run, timeout):
    if monitor.get("mcu-pins") != RELEASED_PINS or monitor.get("mcu-keys") != "":
        raise RuntimeError("unexpected power-on pin levels or held keys")

    monitor.request("cont")
    return wait_frame(monitor, run / "released.ppm", "Err-free DX Live View + shooting HUD",
                      is_shooting_hud, timeout, samples=3)


def run_test(seed, timeout, run, *, check, machine_options=(), env=None, eg_override=None):
    machine, bios = verified_images()
    if eg_override is not None:
        bios = eg_override
    # QEMU can write NAND during startup. Give each run a disposable copy.
    with tempfile.TemporaryDirectory(dir=run) as scratch, tempfile.TemporaryDirectory() as sockdir:
        scratch = Path(scratch)
        nand = scratch / "nand.img"
        shutil.copyfile(seed, nand)
        bayer = make_dx_fixture(scratch)
        address = str(Path(sockdir) / "qmp.sock")
        machine = ",".join((machine, *machine_options, *dx_options(bayer),
                            "nand=" + str(nand).replace(",", ",,")))
        args = command(machine, SMP, "-bios", bios, "-no-reboot")
        args[args.index("-qmp") + 1] = f"unix:{address},server=on,wait=off"

        with (run / "qemu.log").open("wb") as log, subprocess.Popen(
            args, stdin=subprocess.DEVNULL, stdout=log, stderr=log, env=env,
        ) as proc, socket.socket(socket.AF_UNIX) as sock:
            try:
                sock.settimeout(10)
                deadline = time.monotonic() + 20
                while not Path(address).exists():
                    if proc.poll() is not None or time.monotonic() >= deadline:
                        raise RuntimeError("QEMU did not open the QMP socket")
                    time.sleep(0.1)
                sock.connect(address)
                monitor = Monitor(sock)
                with monitor.replies:
                    monitor.request("qmp_capabilities")
                    check_dx_source(monitor, bayer)
                    check(monitor, run, timeout)
                    monitor.request("quit")
                    proc.wait(timeout=10)
            finally:
                if proc.poll() is None:
                    proc.kill()
            if proc.returncode != 0:
                raise RuntimeError(f"QEMU exit={proc.returncode}")
            print("QEMU exit=0")


def board_log_counts(path):
    log = path.read_text(encoding="utf-8", errors="replace")
    # The Z9Lab group handler logs every accepted strobe. A zero bitmap has
    # no output lanes selected, so count these lines independently of MMIO faults.
    log, idle_strobes = IDLE_GROUP_STROBE.subn("", log)
    faults = {name: len(re.findall(pattern, log, re.I))
              for name, pattern in LOG_CHECKS.items()}
    return faults, idle_strobes


def check_board_log(path):
    faults, idle_strobes = board_log_counts(path)
    if any(faults.values()):
        raise RuntimeError(f"QEMU log faults: {faults} (zero-bitmap strobes={idle_strobes})")
    print(f"PASS QEMU log {faults}, zero-bitmap strobes={idle_strobes}", flush=True)
