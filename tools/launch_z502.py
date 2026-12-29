#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Unified Nikon Z50II C1.03 QEMU + WebUI launcher."""

from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import socket
from stat import S_ISREG, S_ISSOCK
import subprocess
import sys
import threading
import time
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import apply_patch_map  # noqa: E402
import eg_patch_check  # noqa: E402
import make_dx_bayer  # noqa: E402
import zplugin_to_patchmap  # noqa: E402

SCHEMA = "z502-c103-launch-plan/1"
MACHINE_NAME = "nikon-z502-c103"
REQUIRED_SMP = "4,maxcpus=5"
FORBIDDEN_OPTIONS = (
    "mcu-peer",
    "image-in-dram",
    "gfx-skip-unmodelled",
    "guest_writes",
)
DX_PATTERN_MAP = {
    "colorbars": "bars",
    "checkerboard": "checkerboard",
}
MODE_ADC_MAP: dict[str, int] = {
    "P": 118,
    "S": 490,
    "A": 1010,
    "M": 1531,
    "U3": 2034,
    "U2": 2535,
    "U1": 3048,
    "SCN": 3571,
    "AUTO": 3964,
}
DEFAULT_CONFIG = REPO_ROOT / ".local" / "config.json"
DEFAULT_IDENTITY = REPO_ROOT / "config" / "firmware-c103.json"
DEFAULT_WEBUI_HOST = "127.0.0.1"
DEFAULT_WEBUI_PORT = 8765
DEFAULT_SD_SIZE_GB = 4


def parse_mode_adc(raw: str) -> tuple[str | None, int]:
    """Parse a Z50II mode dial preset name or raw 12-bit ADC value (0..4095)."""
    text = raw.strip()
    if not text:
        raise ValueError(
            f"Invalid --mode value {raw!r}; expected one of "
            f"{', '.join(MODE_ADC_MAP)} or an integer in 0..4095"
        )
    upper = text.upper()
    if upper in MODE_ADC_MAP:
        return upper, MODE_ADC_MAP[upper]
    if re.fullmatch(r"[+-]?[0-9]+", text):
        value = int(text, 10)
        if 0 <= value <= 4095:
            return None, value
        raise ValueError(f"Invalid --mode ADC value {value}; must be between 0 and 4095")
    raise ValueError(
        f"Invalid --mode value {raw!r}; expected one of "
        f"{', '.join(MODE_ADC_MAP)} or an integer in 0..4095"
    )


def escape_qemu_opt(value: str | Path) -> str:
    """Escape commas for QEMU comma-separated option lists."""
    return str(value).replace(",", ",,")


def resolve_config_base(config_path: Path) -> Path:
    """Resolve the repository root corresponding to a local config file."""
    resolved = config_path.resolve()
    if resolved.parent.name == ".local":
        return resolved.parent.parent
    return resolved.parent


def resolve_path(base_dir: Path, raw: str | Path) -> Path:
    path = Path(raw)
    return path.resolve() if path.is_absolute() else (base_dir / path).resolve()


def require_regular_file(path: Path, label: str) -> Path:
    try:
        info = path.stat()
    except FileNotFoundError:
        raise ValueError(f"{label} does not exist: {path}") from None
    except OSError as exc:
        raise ValueError(f"{label} cannot be accessed ({path}): {exc}") from None
    if not S_ISREG(info.st_mode):
        raise ValueError(f"{label} must be a regular file: {path}")
    if info.st_size <= 0:
        raise ValueError(f"{label} is empty: {path}")
    return path


def load_local_config(config_path: Path) -> tuple[dict[str, Any], Path]:
    if not config_path.is_file():
        raise ValueError(
            f"Local config not found: {config_path} "
            "(copy config/local.example.json to .local/config.json)"
        )
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Failed to parse local config {config_path}: {exc}") from None
    if not isinstance(data, dict):
        raise ValueError(f"Local config must be a JSON object: {config_path}")
    return data, resolve_config_base(config_path)


def create_sparse_sd_image(path: Path, size_gb: int) -> Path:
    """Create a sparse raw SD card image of size_gb GiB."""
    if size_gb <= 0:
        raise ValueError(f"--sd-size-gb must be positive, got {size_gb}")
    size_bytes = size_gb * 1024 * 1024 * 1024
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    path.touch(exist_ok=False)
    if os.name == "nt" and shutil.which("fsutil"):
        subprocess.run(
            ["fsutil", "sparse", "setflag", str(path)],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    elif shutil.which("wslpath") and shutil.which("fsutil.exe"):
        try:
            win_path = subprocess.check_output(
                ["wslpath", "-w", str(path)], text=True
            ).strip()
            if re.match(r"^[A-Za-z]:\\", win_path):
                subprocess.run(
                    ["fsutil.exe", "sparse", "setflag", win_path],
                    check=False,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
        except (OSError, subprocess.SubprocessError):
            pass
    with path.open("r+b") as stream:
        stream.truncate(size_bytes)
    return path


def validate_command_safety(
    qemu_cmd: list[str],
    *,
    seed_nand: Path | None = None,
    disposable_nand: Path | None = None,
) -> dict[str, Any]:
    """Enforce hard QEMU safety invariants before launch or dry-run output."""
    if not qemu_cmd:
        raise ValueError("Empty QEMU command")

    # 1. Forbidden option scan across the entire command line
    for token in qemu_cmd:
        lowered = token.lower()
        for forbidden in FORBIDDEN_OPTIONS:
            if forbidden in lowered:
                raise ValueError(
                    f"Forbidden QEMU option detected ({forbidden!r}) in argument: {token}"
                )

    # 2. Enforce -machine nikon-z502-c103,...
    try:
        machine_idx = qemu_cmd.index("-machine")
        machine_arg = qemu_cmd[machine_idx + 1]
    except (ValueError, IndexError):
        raise ValueError("Missing -machine argument in QEMU command") from None
    if machine_arg != MACHINE_NAME and not machine_arg.startswith(f"{MACHINE_NAME},"):
        raise ValueError(
            f"Expected -machine {MACHINE_NAME}[,...], got {machine_arg!r}"
        )

    # 3. Enforce -smp 4,maxcpus=5
    try:
        smp_idx = qemu_cmd.index("-smp")
        smp_arg = qemu_cmd[smp_idx + 1]
    except (ValueError, IndexError):
        raise ValueError("Missing -smp argument in QEMU command") from None
    if smp_arg != REQUIRED_SMP:
        raise ValueError(
            f"Safety violation: -smp must be {REQUIRED_SMP!r}, got {smp_arg!r}"
        )

    # 4. Enforce seed NAND isolation
    seed_isolated = True
    if seed_nand is not None:
        if disposable_nand is None:
            raise ValueError("Seed NAND configured without disposable NAND copy path")
        if seed_nand.resolve() == disposable_nand.resolve():
            raise ValueError(
                f"Refusing to mount seed NAND directly (must use disposable copy): {seed_nand}"
            )
        seed_isolated = True

    return {
        "ok": True,
        "machine": MACHINE_NAME,
        "smp_enforced": REQUIRED_SMP,
        "forbidden_options_absent": list(FORBIDDEN_OPTIONS),
        "seed_nand_isolated": seed_isolated,
    }


def _default_run_dir(base_dir: Path, state_cfg: dict[str, Any]) -> Path:
    runs_raw = state_cfg.get("runs_dir", ".local/runs")
    runs_root = resolve_path(base_dir, runs_raw)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    return runs_root / f"launch-{stamp}-{secrets.token_hex(4)}"


def _format_qmp_arg(qmp_socket: str) -> str:
    if qmp_socket.startswith("tcp:"):
        if "server=" in qmp_socket:
            return qmp_socket
        return f"{qmp_socket},server=on,wait=off"
    if qmp_socket.startswith("unix:"):
        if "server=" in qmp_socket:
            return qmp_socket
        return f"{qmp_socket},server=on,wait=off"
    return f"unix:{escape_qemu_opt(qmp_socket)},server=on,wait=off"


def build_launch_plan(args: argparse.Namespace) -> dict[str, Any]:
    """Validate inputs, enforce safety rules, and build the launch plan."""
    config_path = args.config.resolve()
    local_cfg, base_dir = load_local_config(config_path)
    inputs_cfg = local_cfg.get("inputs", {})
    state_cfg = local_cfg.get("state", {})
    if not isinstance(inputs_cfg, dict) or not isinstance(state_cfg, dict):
        raise ValueError("Config 'inputs' and 'state' must be JSON objects")

    identity_path = args.identity.resolve()
    if not identity_path.is_file():
        raise ValueError(f"Firmware identity file not found: {identity_path}")

    # Validate WebUI port
    if not (1 <= args.webui_port <= 65535):
        raise ValueError(f"--webui-port must be between 1 and 65535, got {args.webui_port}")

    # Resolve run directory (auto-created sessions get a unique temp dir cleaned on exit)
    auto_run_dir = args.run_dir is None
    run_dir = (
        args.run_dir.resolve()
        if args.run_dir is not None
        else _default_run_dir(base_dir, state_cfg)
    )

    # Resolve QEMU executable
    if args.qemu is not None:
        qemu_bin = args.qemu.resolve()
    else:
        build_dir = resolve_path(base_dir, state_cfg.get("build_dir", ".local/build"))
        qemu_bin = build_dir / "qemu-system-aarch64"

    # Resolve mandatory firmware inputs
    for key in ("ex", "loader", "snor_user"):
        if not inputs_cfg.get(key):
            raise ValueError(f"Missing required config key: inputs.{key}")
    ex_path = require_regular_file(resolve_path(base_dir, inputs_cfg["ex"]), "inputs.ex")
    loader_path = require_regular_file(
        resolve_path(base_dir, inputs_cfg["loader"]), "inputs.loader"
    )
    snor_user_path = require_regular_file(
        resolve_path(base_dir, inputs_cfg["snor_user"]), "inputs.snor_user"
    )

    # Optional mode dial preset or raw 12-bit ADC1 CH1 value
    mode_name: str | None = None
    mcu_mode_adc: int | None = None
    if args.mode is not None:
        mode_name, mcu_mode_adc = parse_mode_adc(args.mode)

    # EG firmware & --eg-override / --zplugin validation
    if args.eg_override is not None and args.zplugin is not None:
        raise ValueError("--zplugin cannot be used together with --eg-override")

    zplugin_input_path: Path | None = None
    zplugin_base_eg_path: Path | None = None
    zplugin_patch_map_path: Path | None = None
    if args.zplugin is not None:
        zplugin_input_path = require_regular_file(args.zplugin.resolve(), "--zplugin")
        if not inputs_cfg.get("eg"):
            raise ValueError("Missing required config key: inputs.eg")
        zplugin_base_eg_path = require_regular_file(
            resolve_path(base_dir, inputs_cfg["eg"]), "inputs.eg"
        )
        zplugin_patch_map_path = run_dir / "zplugin.patch-map.json"
        bios_path = run_dir / "eg-zplugin-patched.bi"
        eg_summary = f"EG: pending zplugin patch -> {bios_path.name}"
        eg_mode = "zplugin"
    elif args.eg_override is not None:
        eg_override_path = args.eg_override.resolve()
        eg_summary = eg_patch_check.check_eg_patch(eg_override_path, identity=identity_path)
        bios_path = eg_override_path
        eg_mode = "override"
    else:
        if not inputs_cfg.get("eg"):
            raise ValueError("Missing required config key: inputs.eg")
        bios_path = require_regular_file(resolve_path(base_dir, inputs_cfg["eg"]), "inputs.eg")
        eg_summary = eg_patch_check.check_eg_patch(None, identity=identity_path)
        eg_mode = "stock"

    # Seed NAND -> disposable copy inside run_dir (never mutate seed)
    seed_nand: Path | None = None
    disposable_nand: Path | None = None
    if not args.no_nand:
        if args.nand_seed is not None:
            seed_nand = require_regular_file(args.nand_seed.resolve(), "--nand-seed")
        elif inputs_cfg.get("nand"):
            seed_nand = require_regular_file(
                resolve_path(base_dir, inputs_cfg["nand"]), "inputs.nand"
            )
        if seed_nand is not None:
            disposable_nand = run_dir / "nand.img"

    # SD card: either mount existing --sd-image or plan a sparse raw card in run_dir
    sd_image_path: Path | None = None
    sd_format = "raw"
    sd_action = "disabled"
    sd_size_bytes = 0
    if args.sd_image is not None:
        sd_image_path = require_regular_file(args.sd_image.resolve(), "--sd-image")
        sd_format = "qcow2" if sd_image_path.suffix.lower() == ".qcow2" else "raw"
        sd_action = "existing"
        sd_size_bytes = sd_image_path.stat().st_size
    elif not args.no_sd:
        if args.sd_size_gb <= 0:
            raise ValueError(f"--sd-size-gb must be positive, got {args.sd_size_gb}")
        sd_image_path = run_dir / f"sd-{args.sd_size_gb}g.img"
        sd_format = "raw"
        sd_action = "create_sparse"
        sd_size_bytes = args.sd_size_gb * 1024 * 1024 * 1024

    # Optional DX 5600x3728 14-bit RGGB Bayer frame
    dx_bayer_path: Path | None = None
    if args.dx_pattern is not None:
        dx_bayer_path = run_dir / f"dx-{args.dx_pattern}.nz9raw1"

    # QMP socket path
    if args.qmp_socket is not None:
        qmp_socket = args.qmp_socket
    else:
        qmp_socket = str(run_dir / "qmp.sock")

    # Assemble -machine nikon-z502-c103,...
    machine_parts = [
        MACHINE_NAME,
        f"mcu-image={escape_qemu_opt(ex_path)}",
        f"loader={escape_qemu_opt(loader_path)}",
        f"snor-user={escape_qemu_opt(snor_user_path)}",
    ]
    if disposable_nand is not None:
        machine_parts.append(f"nand={escape_qemu_opt(disposable_nand)}")
    if args.lens:
        machine_parts.append("lens=on")
    if args.battery_standin:
        machine_parts.append("battery-standin=on")
    if dx_bayer_path is not None:
        machine_parts.append("z9-capture=on")
        machine_parts.append(f"z9-capture-raw={escape_qemu_opt(dx_bayer_path)}")
    if mcu_mode_adc is not None:
        machine_parts.append(f"mcu-mode-adc={mcu_mode_adc}")
    if sd_image_path is not None:
        machine_parts.append("zf-sd-drive=sd0")
    for extra in args.extra_machine_opt or ():
        if not extra or "," in extra:
            raise ValueError(f"Invalid --extra-machine-opt value: {extra!r}")
        machine_parts.append(extra)

    machine_arg = ",".join(machine_parts)

    # Assemble QEMU command line
    qemu_cmd = [
        str(qemu_bin),
        "-machine",
        machine_arg,
        "-accel",
        "tcg",
        "-smp",
        REQUIRED_SMP,
        "-display",
        "none",
        "-nodefaults",
        "-no-reboot",
        "-bios",
        str(bios_path),
    ]
    if sd_image_path is not None:
        qemu_cmd.extend([
            "-drive",
            f"if=none,id=sd0,format={sd_format},file={escape_qemu_opt(sd_image_path)}",
        ])
    qemu_cmd.extend(["-qmp", _format_qmp_arg(qmp_socket)])

    # Run hard safety checks
    safety = validate_command_safety(
        qemu_cmd,
        seed_nand=seed_nand,
        disposable_nand=disposable_nand,
    )
    safety["eg_check"] = eg_summary
    safety["eg_mode"] = eg_mode

    # Optional WebUI command & URL
    webui_url: str | None = None
    webui_cmd: list[str] | None = None
    if args.webui:
        webui_url = f"http://{args.webui_host}:{args.webui_port}/"
        webui_cmd = [
            sys.executable,
            str(REPO_ROOT / "tools" / "webui.py"),
            "--host",
            args.webui_host,
            "--port",
            str(args.webui_port),
            "--qmp-socket",
            qmp_socket,
        ]
        if sd_image_path is not None:
            webui_cmd.extend(["--sd-image", str(sd_image_path)])

    plan: dict[str, Any] = {
        "schema": SCHEMA,
        "dry_run": bool(args.dry_run),
        "qemu_command": qemu_cmd,
        "webui_command": webui_cmd,
        "webui_url": webui_url,
        "qmp_socket": qmp_socket,
        "paths": {
            "config": str(config_path),
            "identity": str(identity_path),
            "qemu": str(qemu_bin),
            "run_dir": str(run_dir),
            "qemu_log": str(run_dir / "qemu.log"),
            "bios": str(bios_path),
            "ex": str(ex_path),
            "loader": str(loader_path),
            "snor_user": str(snor_user_path),
            "nand_seed": str(seed_nand) if seed_nand is not None else None,
            "nand_copy": str(disposable_nand) if disposable_nand is not None else None,
            "sd_image": str(sd_image_path) if sd_image_path is not None else None,
            "dx_bayer": str(dx_bayer_path) if dx_bayer_path is not None else None,
            "zplugin_input": str(zplugin_input_path) if zplugin_input_path is not None else None,
            "zplugin_base_eg": str(zplugin_base_eg_path) if zplugin_base_eg_path is not None else None,
            "zplugin_patch_map": (
                str(zplugin_patch_map_path) if zplugin_patch_map_path is not None else None
            ),
        },
        "options": {
            "lens": bool(args.lens),
            "battery_standin": bool(args.battery_standin),
            "mode": mode_name,
            "mcu_mode_adc": mcu_mode_adc,
            "zplugin": bool(zplugin_input_path is not None),
            "dx_pattern": args.dx_pattern,
            "sd_action": sd_action,
            "sd_format": sd_format if sd_image_path is not None else None,
            "sd_size_bytes": sd_size_bytes,
            "webui": bool(args.webui),
            "webui_host": args.webui_host if args.webui else None,
            "webui_port": args.webui_port if args.webui else None,
            "auto_run_dir": auto_run_dir,
            "keep_session": bool(getattr(args, "keep_session", False)),
        },
        "safety_checks": safety,
    }
    return plan


def prepare_run_artifacts(plan: dict[str, Any]) -> None:
    """Materialize optional zplugin EG image, disposable NAND copy, sparse SD card, and DX Bayer frame."""
    paths = plan["paths"]
    opts = plan["options"]
    run_dir = Path(paths["run_dir"])
    run_dir.mkdir(parents=True, exist_ok=True)

    # 0. Offline zplugin -> patch map -> patched EG image (never mutates stock base EG)
    if (
        opts.get("zplugin")
        and paths.get("zplugin_input")
        and paths.get("zplugin_base_eg")
        and paths.get("zplugin_patch_map")
    ):
        zplugin_input = Path(paths["zplugin_input"])
        base_eg = Path(paths["zplugin_base_eg"])
        patch_map_path = Path(paths["zplugin_patch_map"])
        derived_eg = Path(paths["bios"])
        identity_path = Path(paths["identity"])

        protected_map = (zplugin_input, base_eg, identity_path)
        zplugin_to_patchmap.require_distinct(patch_map_path, protected_map)
        patch_map, _summary = zplugin_to_patchmap.convert_zplugin(
            zplugin_input,
            base_path=base_eg,
            eg_config=identity_path,
        )
        zplugin_to_patchmap.atomic_write_json(patch_map_path, patch_map, protected_map)

        protected_eg = (base_eg, patch_map_path, identity_path, zplugin_input)
        apply_patch_map.require_distinct(derived_eg, protected_eg)
        image, report = apply_patch_map.prepare_image(base_eg, patch_map_path)
        eg_status = apply_patch_map.check_eg_metadata(
            identity_path, image, report["output_sha256"]
        )
        apply_patch_map.atomic_write(derived_eg, image, protected_eg)
        plan["safety_checks"]["eg_check"] = eg_status

    # 1. Disposable NAND copy
    if paths["nand_seed"] and paths["nand_copy"]:
        seed = Path(paths["nand_seed"])
        copy = Path(paths["nand_copy"])
        if seed.resolve() == copy.resolve():
            raise ValueError("Refusing to overwrite seed NAND")
        shutil.copyfile(seed, copy)

    # 2. Sparse SD image
    if opts["sd_action"] == "create_sparse" and paths["sd_image"]:
        size_gb = opts["sd_size_bytes"] // (1024 * 1024 * 1024)
        create_sparse_sd_image(Path(paths["sd_image"]), size_gb)

    # 3. Synthetic DX 5600x3728 14-bit RGGB Bayer frame (NZ9RAW1)
    if opts["dx_pattern"] and paths["dx_bayer"]:
        bayer_path = Path(paths["dx_bayer"])
        if bayer_path.exists():
            bayer_path.unlink()
        pattern = DX_PATTERN_MAP[opts["dx_pattern"]]
        make_dx_bayer.write_frame(bayer_path, pattern=pattern, framed=True)
        make_dx_bayer.verify_frame(bayer_path)


def _terminate_proc(proc: subprocess.Popen[Any] | None, name: str) -> None:
    if proc is None or proc.poll() is not None:
        return
    try:
        if os.name != "nt":
            os.killpg(proc.pid, signal.SIGTERM)
        else:
            proc.terminate()
    except (OSError, ProcessLookupError):
        return
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        try:
            if os.name != "nt":
                os.killpg(proc.pid, signal.SIGKILL)
            else:
                proc.kill()
        except (OSError, ProcessLookupError):
            pass
        proc.wait()
        print(f"Warning: {name} did not exit cleanly after SIGTERM; killed.", file=sys.stderr)


def _unlink_socket(path_str: str | None, *, run_dir: Path, force: bool = False) -> None:
    if not path_str or path_str.startswith("tcp:"):
        return
    raw = path_str[5:] if path_str.startswith("unix:") else path_str
    raw = raw.split(",", 1)[0]
    if not raw:
        return
    sock_path = Path(raw)
    try:
        in_run_dir = sock_path.resolve().is_relative_to(run_dir.resolve())
    except OSError:
        in_run_dir = False
    if not (in_run_dir or force):
        return
    try:
        mode = sock_path.lstat().st_mode
    except OSError:
        return
    if S_ISSOCK(mode):
        try:
            sock_path.unlink()
        except OSError:
            pass


def _wait_qmp_ready(endpoint: str, proc: subprocess.Popen[Any], timeout: float = 10.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            return False
        try:
            if endpoint.startswith("tcp:"):
                host, _, port = endpoint[4:].partition(":")
                with socket.create_connection((host, int(port)), timeout=0.5):
                    return True
            raw = endpoint[5:] if endpoint.startswith("unix:") else endpoint
            raw = raw.split(",", 1)[0]
            if hasattr(socket, "AF_UNIX"):
                with socket.socket(socket.AF_UNIX) as sock:
                    sock.settimeout(0.5)
                    sock.connect(raw)
                    return True
            return Path(raw).exists()
        except OSError:
            time.sleep(0.1)
    return False


class ManagedQemuSession:
    """Own a QEMU process and its disposable session directory / temp card."""

    def __init__(self, plan: dict[str, Any]) -> None:
        self.plan = plan
        self.run_dir = Path(plan["paths"]["run_dir"])
        self.log_path = Path(plan["paths"]["qemu_log"])
        self.lock = threading.Lock()
        self.qemu_proc: subprocess.Popen[Any] | None = None
        self.log_file: Any = None
        self.restart_count = 0
        self.restarting = False
        self._cleaned = False
        qmp_raw = str(plan.get("qmp_socket") or "")
        self._preexisting_socket = (
            bool(qmp_raw) and not qmp_raw.startswith("tcp:")
            and Path(qmp_raw.removeprefix("unix:").split(",", 1)[0]).exists()
        )

    def _spawn(self, *, append_log: bool = False) -> subprocess.Popen[Any]:
        _unlink_socket(
            self.plan.get("qmp_socket"),
            run_dir=self.run_dir,
            force=not self._preexisting_socket,
        )
        mode = "ab" if append_log else "wb"
        self.log_file = self.log_path.open(mode)
        popen_kwargs: dict[str, Any] = {
            "stdin": subprocess.DEVNULL,
            "stdout": self.log_file,
            "stderr": self.log_file,
        }
        if os.name != "nt":
            popen_kwargs["start_new_session"] = True
        self.qemu_proc = subprocess.Popen(self.plan["qemu_command"], **popen_kwargs)
        return self.qemu_proc

    def _close_log(self) -> None:
        if self.log_file is not None:
            try:
                self.log_file.close()
            except OSError:
                pass
            self.log_file = None

    def start(self) -> subprocess.Popen[Any]:
        with self.lock:
            prepare_run_artifacts(self.plan)
            plan_path = self.run_dir / "launch-plan.json"
            plan_path.write_text(json.dumps(self.plan, indent=2) + "\n", encoding="utf-8")
            proc = self._spawn(append_log=False)
        if self.plan["options"].get("webui"):
            _wait_qmp_ready(self.plan["qmp_socket"], proc, timeout=5.0)
        return proc

    def restart(self) -> dict[str, Any]:
        with self.lock:
            self.restarting = True
            try:
                _terminate_proc(self.qemu_proc, "QEMU")
                self.qemu_proc = None
                self._close_log()
                # Refresh disposable NAND copy from seed without touching user SD image.
                paths = self.plan["paths"]
                if paths.get("nand_seed") and paths.get("nand_copy"):
                    seed = Path(paths["nand_seed"])
                    copy = Path(paths["nand_copy"])
                    if seed.resolve() == copy.resolve():
                        raise ValueError("Refusing to overwrite seed NAND")
                    shutil.copyfile(seed, copy)
                proc = self._spawn(append_log=True)
                self.restart_count += 1
            finally:
                self.restarting = False
        _wait_qmp_ready(self.plan["qmp_socket"], proc, timeout=10.0)
        return {"restarts": self.restart_count}

    def poll(self) -> int | None:
        with self.lock:
            if self.restarting or self.qemu_proc is None:
                return None
            return self.qemu_proc.poll()

    def cleanup(self, *, failed: bool = False) -> None:
        with self.lock:
            if self._cleaned:
                return
            self._cleaned = True
            proc = self.qemu_proc
            self.qemu_proc = None
            _terminate_proc(proc, "QEMU")
            self._close_log()

        paths = self.plan["paths"]
        opts = self.plan["options"]
        auto_run_dir = bool(opts.get("auto_run_dir"))
        keep_session = bool(opts.get("keep_session"))

        _unlink_socket(
            self.plan.get("qmp_socket"),
            run_dir=self.run_dir,
            force=not self._preexisting_socket,
        )

        if keep_session:
            return

        # Always remove temporary sparse SD cards created for auto sessions.
        if auto_run_dir and opts.get("sd_action") == "create_sparse" and paths.get("sd_image"):
            Path(paths["sd_image"]).unlink(missing_ok=True)

        if auto_run_dir:
            if failed and self.log_path.is_file():
                for key in ("nand_copy", "dx_bayer", "bios", "zplugin_patch_map"):
                    if key == "bios" and not opts.get("zplugin"):
                        continue
                    target = paths.get(key)
                    if target:
                        Path(target).unlink(missing_ok=True)
            else:
                shutil.rmtree(self.run_dir, ignore_errors=True)


def run_live(plan: dict[str, Any]) -> int:
    """Prepare artifacts and launch QEMU (and optionally WebUI)."""
    qemu_bin = Path(plan["paths"]["qemu"])
    if not qemu_bin.is_file():
        raise ValueError(
            f"QEMU executable not found: {qemu_bin} "
            "(build with tools/build.py or pass --qemu)"
        )

    session = ManagedQemuSession(plan)
    failed = False
    webui_server = None
    webui_thread: threading.Thread | None = None

    def _handle_stop(_signum: int, _frame: Any) -> None:
        raise KeyboardInterrupt

    previous_handlers: dict[int, Any] = {}
    for sig_name in ("SIGTERM", "SIGBREAK"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            previous_handlers[sig] = signal.getsignal(sig)
            signal.signal(sig, _handle_stop)

    try:
        session.start()

        print(f"Run directory: {plan['paths']['run_dir']}", flush=True)
        print(f"Safety check: {plan['safety_checks']['eg_check']}", flush=True)
        print(f"QMP socket: {plan['qmp_socket']}", flush=True)
        if plan["webui_url"]:
            print(f"WebUI URL: {plan['webui_url']}", flush=True)

        if plan["options"].get("webui"):
            if str(REPO_ROOT) not in sys.path:
                sys.path.insert(0, str(REPO_ROOT))
            from z502_webui.server import create_server

            opts = plan["options"]
            webui_server = create_server(
                opts["webui_host"] or DEFAULT_WEBUI_HOST,
                opts["webui_port"] or DEFAULT_WEBUI_PORT,
                plan["qmp_socket"],
                plan["paths"]["sd_image"],
                on_restart=session.restart,
                session_dir=Path(plan["paths"]["run_dir"]) / "webui-tmp",
            )
            webui_thread = threading.Thread(
                target=webui_server.serve_forever,
                kwargs={"poll_interval": 0.2},
                daemon=True,
            )
            webui_thread.start()

        while True:
            rc = session.poll()
            if rc is not None:
                failed = rc != 0
                return rc
            if webui_thread is not None and not webui_thread.is_alive():
                failed = True
                return 1
            time.sleep(0.25)
    except KeyboardInterrupt:
        return 0
    except BaseException:
        failed = True
        raise
    finally:
        if webui_server is not None:
            try:
                webui_server.camera.release_inputs()
            except Exception:
                pass
            try:
                webui_server.shutdown()
            except Exception:
                pass
            if webui_thread is not None:
                webui_thread.join(timeout=5)
            try:
                webui_server.server_close()
            except Exception:
                pass
        session.cleanup(failed=failed)
        for sig, previous in previous_handlers.items():
            signal.signal(sig, previous)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Unified Nikon Z50II C1.03 QEMU + WebUI launcher."
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_CONFIG,
        help="Path to local config JSON (default: .local/config.json)",
    )
    parser.add_argument(
        "--identity",
        type=Path,
        default=DEFAULT_IDENTITY,
        help="Path to firmware-c103.json identity manifest",
    )
    parser.add_argument(
        "--qemu",
        type=Path,
        default=None,
        help="Override path to qemu-system-aarch64 executable",
    )
    parser.add_argument(
        "--run-dir",
        type=Path,
        default=None,
        help="Per-run output directory (default: unique temp dir under .local/runs/launch-<timestamp>-<id>/)",
    )
    parser.add_argument(
        "--keep-session",
        action="store_true",
        help="Retain the auto-created temporary session directory and sparse SD card on exit",
    )
    parser.add_argument(
        "--nand-seed",
        type=Path,
        default=None,
        help="Override seed NAND image to copy into run-dir (seed is never modified)",
    )
    parser.add_argument(
        "--no-nand",
        action="store_true",
        help="Do not attach a NAND image",
    )
    sd_group = parser.add_mutually_exclusive_group()
    sd_group.add_argument(
        "--sd-size-gb",
        type=int,
        default=DEFAULT_SD_SIZE_GB,
        help="Size in GiB of auto-created sparse raw SD card (default: 4)",
    )
    sd_group.add_argument(
        "--sd-image",
        type=Path,
        default=None,
        help="Mount an existing raw or qcow2 SD card image instead of creating one",
    )
    sd_group.add_argument(
        "--no-sd",
        action="store_true",
        help="Do not attach an SD card drive",
    )
    parser.add_argument(
        "--dx-pattern",
        choices=("colorbars", "checkerboard"),
        default=None,
        help="Auto-generate a 5600x3728 14-bit RGGB NZ9RAW1 Bayer frame",
    )
    parser.add_argument(
        "--lens",
        action="store_true",
        help="Enable emulated Z-mount lens (lens=on)",
    )
    parser.add_argument(
        "--battery-standin",
        action="store_true",
        help="Enable synthetic SPI4 battery stand-in (battery-standin=on)",
    )
    parser.add_argument(
        "--mode",
        default=None,
        help=(
            "Z50II mode dial preset (P|S|A|M|U1|U2|U3|SCN|AUTO, case-insensitive) "
            "or raw 12-bit ADC1 CH1 value (0..4095) mapped to mcu-mode-adc=<val>"
        ),
    )
    parser.add_argument(
        "--eg-override",
        type=Path,
        default=None,
        help="Optional external C1.03 EG firmware image (validated via eg_patch_check.py)",
    )
    parser.add_argument(
        "--zplugin",
        type=Path,
        default=None,
        help=(
            "Optional .zplugin.json or v6 .zplugin package; offline-synthesizes a "
            "temporary patched EG image under run-dir (mutually exclusive with --eg-override)"
        ),
    )
    parser.add_argument(
        "--webui",
        action="store_true",
        help="Launch tools/webui.py connected to the QEMU QMP socket",
    )
    parser.add_argument(
        "--webui-host",
        default=DEFAULT_WEBUI_HOST,
        choices=(DEFAULT_WEBUI_HOST, "localhost"),
        help="WebUI bind host (default: 127.0.0.1)",
    )
    parser.add_argument(
        "--webui-port",
        type=int,
        default=DEFAULT_WEBUI_PORT,
        help="WebUI HTTP port (default: 8765)",
    )
    parser.add_argument(
        "--qmp-socket",
        default=None,
        help="Override QMP socket path or tcp:127.0.0.1:PORT (default: <run-dir>/qmp.sock)",
    )
    parser.add_argument(
        "--extra-machine-opt",
        action="append",
        default=None,
        help="Optional extra -machine key=value option (forbidden switches are rejected)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate arguments and print the complete JSON launch plan without starting QEMU",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        plan = build_launch_plan(args)
        if args.dry_run:
            print(json.dumps(plan, indent=2))
            return 0
        return run_live(plan)
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
