#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Serve the Nikon Z50II control panel on localhost."""

import argparse
from pathlib import Path
import signal
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from z502_webui.server import DEFAULT_HOST, DEFAULT_PORT, create_server


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog=(
            "Use a QEMU monitor such as -qmp unix:/tmp/z502.sock,server=on,wait=off "
            "or -qmp tcp:127.0.0.1:4444,server=on,wait=off. "
            "Run the WebUI and QEMU on the same host and filesystem (both inside WSL for WSL QEMU)."
        ),
    )
    parser.add_argument("--host", default=DEFAULT_HOST, choices=(DEFAULT_HOST, "localhost"))
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="HTTP port (default: 8765)")
    parser.add_argument("--qmp-socket", default=".local/qmp.sock",
                        help="Unix monitor socket path or tcp:127.0.0.1:PORT")
    parser.add_argument("--sd-image", type=Path, help="offline raw FAT32 or qcow2 card image")
    parser.add_argument("--qemu-img", default="qemu-img", help="qemu-img executable for qcow2 cards")
    parser.add_argument("--dry-run", action="store_true",
                        help="simulate frames, camera controls and an example SD card offline")
    args = parser.parse_args(argv)

    try:
        server = create_server(
            args.host, args.port, args.qmp_socket, args.sd_image, args.qemu_img, dry_run=args.dry_run
        )
    except (OSError, ValueError, OverflowError) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")

    def _handle_stop(_signum, _frame):
        raise KeyboardInterrupt

    previous_handlers = {}
    for sig_name in ("SIGTERM", "SIGBREAK"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            previous_handlers[sig] = signal.getsignal(sig)
            signal.signal(sig, _handle_stop)

    try:
        with server:
            host, port = server.server_address
            mode = " (dry run)" if args.dry_run else ""
            print(f"Nikon Z50II WebUI{mode} at http://{host}:{port}/", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                server.camera.release_inputs()
    finally:
        for sig, previous in previous_handlers.items():
            signal.signal(sig, previous)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
