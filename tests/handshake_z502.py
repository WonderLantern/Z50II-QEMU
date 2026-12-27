#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Observe native EX/EG boot frames. A candidate SPI mapping is mandatory."""

import argparse
import json
import os
import re
import subprocess
import tempfile
import threading

from smoke_z502 import ROOT, SMP, command, verified_images

FRAME = re.compile(
    r"Z502_FRAME dir=(EX->EG|EG->EX) bytes=256 spi=(\d+) sio=(\d+) "
    r"family=(\d+) route=(\d+) kind=(\d+) len=(\d+) count=(\d+) index=(\d+) sum=(ok|BAD)$"
)


def check_frames(lines, pairs):
    """Check only complete native 128-word transfers, never TX/RX attempts."""
    counts = {"EG->EX": 0, "EX->EG": 0}
    for line in lines:
        if "Z502_FRAME" not in line:
            continue
        match = FRAME.search(line.strip())
        if not match:
            raise ValueError("malformed frame observation")
        direction, spi, sio, family, _, _, length, count, index, checksum = match.groups()
        if (f"{spi}:{sio}" not in pairs or not int(family) or checksum != "ok"
                or not 1 <= int(index) <= int(count) <= 255
                or not 0 < int(length) <= int(count) * 240):
            raise ValueError(f"invalid frame: {match.group()}")
        counts[direction] += 1
    return counts


def check_boot(lines):
    """Require a native request, its matching reply, and the EG link edge."""
    evidence = {}
    for line in lines:
        if "SYSRESETREQ completed" in line or "SYNTH" in line or "-- stopping" in line:
            raise ValueError("reset, synthetic traffic or unmodeled access")
        for pin, signal in (("PB14", "PB14 -> EXPEED port 3 bit 2 = 1"),
                            ("PE3", "PE3 -> EXPEED port 3 bit 3 = 1"),
                            ("PD12", "PD12 -> EXPEED port 4 bit 3 = 1")):
            if signal in line and (pin != "PD12" or "request" in evidence):
                evidence[pin] = True
        frame = FRAME.search(line.strip())
        if frame and frame.group(4, 5, 7, 8, 9, 10) == ("1", "1", "28", "1", "1", "ok"):
            path = ":".join(frame.group(2, 3))
            if "PB14" in evidence and frame.group(1, 6) == ("EG->EX", "1"):
                evidence.setdefault("request", path)
            if {"request", "PD12", "PE3"} <= evidence.keys() and frame.group(1, 6) == ("EX->EG", "2"):
                evidence.setdefault("reply", path)
        if "reply" in evidence and "EXPEED port 4 bit 7 -> PG6 = 1" in line:
            evidence["PG6"] = True
    missing = {"PB14", "PE3", "PD12", "request", "reply", "PG6"} - evidence.keys()
    if missing:
        raise ValueError("missing boot evidence: " + ", ".join(sorted(missing)))
    return evidence["request"], evidence["reply"]


def observe(machine, bios, seconds):
    # No QMP writes, external media, or payload dumps. The temporary console
    # stays under .local/ even when a guest panic ends the observation early.
    cmd = command(machine, SMP, "-bios", bios, "-no-reboot")
    with tempfile.TemporaryFile(mode="w+t", dir=ROOT / ".local") as log:
        env = {**os.environ, "Z502_TRACE_FRAMES": "1"}
        with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=log, text=True, env=env) as proc:
            watchdog = threading.Timer(seconds + 45, proc.kill)
            watchdog.start()
            try:
                print('{"execute":"qmp_capabilities"}\n{"execute":"cont"}',
                      file=proc.stdin, flush=True)
                start = []
                for line in proc.stdout:
                    start.append(line)
                    msg = json.loads(line)
                    if msg.get("event") == "RESUME" or "error" in msg:
                        break
                try:
                    proc.wait(timeout=seconds)
                    ended_early = True
                except subprocess.TimeoutExpired:
                    ended_early = False
                stdout, _ = proc.communicate('{"execute":"quit"}\n' if not ended_early else None,
                                             timeout=10)
            finally:
                watchdog.cancel()
                if proc.poll() is None:
                    proc.kill()
        log.seek(0)
        return proc.returncode, ended_early, "".join(start) + stdout, log.read().splitlines()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spi-peer", required=True, help="explicit SPI:serial pairs joined by +")
    parser.add_argument("--seconds", type=int, default=5)
    args = parser.parse_args()
    pairs = args.spi_peer.split("+")
    if (not 1 <= args.seconds <= 60 or any(not re.fullmatch("[1-6]:([0-9]|1[01])", p) for p in pairs)
            or len({p[0] for p in pairs}) != len(pairs)
            or len({p[2:] for p in pairs}) != len(pairs)):
        parser.error("expected unique SPI:serial pairs and a 1..60 second run")
    machine, bios = verified_images()
    rc, early, stdout, lines = observe(machine + ",mcu-spi-peer=" + args.spi_peer,
                                       bios, args.seconds)
    for line in lines:
        if any(tag in line for tag in ("both up -- clocking", "Z502_MCU:", "-- stopping",
                                       "z63-mcu-tim10: compare match")):
            print(line)
    try:
        counts = check_frames(lines, pairs)
        print(f"QEMU exit={rc}, native 256-byte frames={counts}", flush=True)
        request, reply = check_boot(lines)
    except ValueError as exc:
        parser.exit(1, f"{exc}\n")
    if rc or early or '"error"' in stdout or '"RESUME"' not in stdout or not all(counts.values()):
        parser.exit(1, "Bidirectional native handshake NOT verified\n")
    print(f"PASS request {request} -> reply {reply} -> PG6 high, PB14/PE3/PD12 observed")


if __name__ == "__main__":
    main()
