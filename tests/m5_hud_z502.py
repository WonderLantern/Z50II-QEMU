#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Audit an Err-free DX Live View shooting HUD with a full battery report."""

import argparse
from functools import partial
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from battery_z502 import check_boot
from live_view_z502 import check_board_log, run_test
from smoke_z502 import QEMU, ROOT, verified_images

# smoke_z502 adds the shared tools directory to sys.path.
from eg_patch_check import check_eg_patch
from m5_hud_audit import main as audit_hud


def check_override_fixtures(run):
    _, stock = verified_images()
    with tempfile.TemporaryDirectory(dir=run) as scratch:
        scratch = Path(scratch)
        truncated = scratch / "truncated.bi"
        with Path(stock).open("rb") as source:
            truncated.write_bytes(source.read(64))
        corrupt = scratch / "all-zero.bi"
        with corrupt.open("wb") as image:
            image.truncate(Path(stock).stat().st_size)

        for path, diagnostic in ((truncated, "EG override size"), (corrupt, "EG override is all zero")):
            result = subprocess.run(
                [sys.executable, __file__, "--eg-override", path,
                 "--nand-seed", scratch / "missing-nand.img"],
                capture_output=True, text=True, timeout=30,
            )
            if result.returncode != 1 or not result.stderr.startswith(f"FAIL {diagnostic}"):
                raise RuntimeError(f"{path.name}: expected EG preflight rejection, got "
                                   f"exit={result.returncode}, stderr={result.stderr.strip()!r}")
            print(f"PASS --eg-override rejected {path.name}: {result.stderr.strip()}", flush=True)

        copy = scratch / "stock-copy.bi"
        shutil.copyfile(stock, copy)
        summary = check_eg_patch(copy)
        if not summary.startswith("EG: stock") or "SHA-256 matches" not in summary:
            raise RuntimeError(f"expected the valid EG copy to match stock: {summary}")
        print(f"PASS --eg-override accepted a valid copy: {summary}", flush=True)


def check_hud_report(run):
    output = run / "hud-audit.json"
    status = audit_hud([
        "--mode-frame", f"shooting={run / 'released.ppm'}",
        "--required-modes", "shooting",
        "--expected-geometry", "720x480",
        "--json-out", str(output),
    ])
    report = json.loads(output.read_text(encoding="utf-8"))
    if status != 0 or report.get("pass") is not True or report.get("errors") != []:
        raise RuntimeError(f"shooting HUD audit failed: {report.get('errors')}")
    print(f"PASS 720x480 shooting HUD audit: {output}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--eg-override", type=Path, help="validate and boot an external EG image")
    parser.add_argument("--nand-seed", type=Path, default=ROOT / ".local/m0-6/nand_prov.img",
                        help="local M0-6 stock LI NAND fixture to copy")
    parser.add_argument("--timeout", type=float, default=45, help="seconds per QMP checkpoint")
    args = parser.parse_args()
    override = args.eg_override
    try:
        print(check_eg_patch(override), flush=True)
    except (OSError, ValueError) as error:
        parser.exit(1, f"FAIL {error}\n")
    if not QEMU.is_file() or not args.nand_seed.is_file():
        parser.error(f"build QEMU and supply the local NAND seed ({args.nand_seed})")
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("--timeout must be finite and positive")

    runs = ROOT / ".local/runs/m5-3b"
    runs.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix="hud-", dir=runs))
    print(f"Local evidence: {run}", flush=True)
    try:
        if override is None:
            check_override_fixtures(run)
        run_test(args.nand_seed, args.timeout, run, check=partial(check_boot, enabled=True),
                 machine_options=("battery-standin=on",), eg_override=override)
        check_board_log(run / "qemu.log")
        check_hud_report(run)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"FAIL {error}\n")


if __name__ == "__main__":
    main()
