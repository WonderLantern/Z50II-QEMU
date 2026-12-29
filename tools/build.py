#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline WSL build of nikon-z502-c103, adapted from WonderLantern/zf-qemu tools/build.py."""

import argparse
import configparser
import hashlib
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
OVERLAY = ROOT / "qemu"
PATCHES = (OVERLAY / "z502.patch", OVERLAY / "zf-gcc.patch",
           OVERLAY / "mcu-0058.patch", OVERLAY / "z502-top.patch",
           OVERLAY / "gfx-0061.patch", OVERLAY / "z502-sd.patch",
           OVERLAY / "still-0059-0060.patch", OVERLAY / "z502-matrix.patch",
           OVERLAY / "z502-dx-sensor.patch",
           OVERLAY / "z502-touch-eye.patch", OVERLAY / "z502-tenc.patch",
           OVERLAY / "z502-battery.patch", OVERLAY / "z502-shutter-lens.patch",
           OVERLAY / "z502-sensorif-dump.patch", OVERLAY / "z502-mode-dial.patch",
           OVERLAY / "z502-stm32-rng.patch",
           OVERLAY / "z502-movie.patch",
           OVERLAY / "z502-movie-lut.patch",
           OVERLAY / "z502-audio-hdmac.patch",
           OVERLAY / "z502-he-still.patch",
           OVERLAY / "z502-scanout-outputs.patch")
QEMU = "3e0bcba1ca7d6607ca49a988d165f052a3a53323"
ZF = "e673d381eda58ac24cfd9c774175d1ca833c9423"
TARGETS = ("qemu-system-aarch64", "qemu-img")
COUNTER = "tests/tcg/plugins/libinsn.so"
OPTIONS = (
    "--target-list=aarch64-softmmu", "--disable-download", "--enable-plugins",
    "--without-default-features", "--enable-tcg", "--enable-tools",
    "--enable-fdt=system", "--enable-pixman", "--disable-debug-info",
    "--disable-docs", "--enable-werror", "--disable-pvg",
)


def pinned_git(repo, revision):
    if not (repo / ".git").exists():
        raise ValueError(f"Missing local Git checkout: {repo} ({revision})")
    git = ["git", "--no-replace-objects", "-C", str(repo)]
    subprocess.run([*git, "cat-file", "-e", revision + "^{commit}"], check=True)
    return git


def export(repo, revision, dest, *paths):
    """Read only pinned Git objects, never modify or copy a dirty worktree."""
    git = pinned_git(repo, revision)
    print(f"Export {repo.name} {revision}", flush=True)
    dest.mkdir(parents=True, exist_ok=True)
    with subprocess.Popen([*git, "archive", revision, *paths], stdout=subprocess.PIPE) as proc:
        # GNU tar on newer Ubuntu can require syscalls absent on WSL1.
        with proc.stdout, tarfile.open(fileobj=proc.stdout, mode="r|") as archive:
            archive.extractall(dest, filter="data")
        if proc.wait():
            raise ValueError(f"Git archive failed for {repo}")


def prepare_sources(source, zf, src):
    export(source, QEMU, src)
    with tempfile.TemporaryDirectory(dir=src.parent) as tmp:
        export(zf, ZF, Path(tmp), "qemu/hw", "qemu/configs", "qemu/include", "qemu/target")
        shutil.copytree(Path(tmp) / "qemu", src, dirs_exist_ok=True)
    for patch in PATCHES:
        subprocess.run(["git", "apply", patch], cwd=src, check=True)


def prepare(args, src):
    prepare_sources(args.source, args.zf, src)
    sub = src / "subprojects"
    for name in ("keycodemapdb", "berkeley-softfloat-3", "berkeley-testfloat-3"):
        wrap = configparser.ConfigParser()
        wrap.read(sub / (name + ".wrap"))
        info = wrap["wrap-git"]
        repo = args.source / "subprojects" / name
        if not (repo / ".git").exists() and args.subprojects:
            repo = args.subprojects / name
        export(repo, info["revision"], sub / name)
        if "patch_directory" in info:
            shutil.copytree(sub / "packagefiles" / info["patch_directory"],
                            sub / name, dirs_exist_ok=True)


def sync_board(src):
    for name in ("nikon-z502-c103.c", "nikon-z502-inputs.h", "nikon-z502-mcu.h",
                 "nikon-z502-sd.h", "nikon-z502-matrix.h",
                 "nikon-z502-sensor-geometry.h", "nikon-z502-touch.h",
                 "nikon-z502-touch-input.h", "nikon-z502-shutter-lens.h",
                 "nikon-z502-battery.h", "nikon-z502-movie.h", "nikon-z502-movie-lut.h",
                 "nikon-z502-audio.h",
                 "nikon-he-runtime.cpp", "nikon-he-forward.inc"):
        path = OVERLAY / "hw/arm" / name
        dest = src / "hw/arm" / name
        data = path.read_bytes()
        if not dest.exists() or data != dest.read_bytes():
            dest.write_bytes(data)


def verify_build(obj):
    for name in TARGETS:
        version = subprocess.check_output([obj / name, "--version"], text=True).splitlines()[0]
        if not re.search(r"\bversion 10\.2\.4\b", version):
            raise ValueError(f"Unexpected {name} version: {version}")
        print(version)
    machines = subprocess.check_output([obj / TARGETS[0], "-machine", "help"], text=True)
    for line in machines.splitlines():
        if line.split()[:1] == ["nikon-z502-c103"]:
            print(line)
            return
    raise ValueError("nikon-z502-c103 is missing from -machine help")


def build(args):
    # Keep the thousands of intermediate files off WSL's slow /mnt drives.
    key = hashlib.sha256(str(ROOT).encode() + QEMU.encode() + ZF.encode()
                         + b"".join(patch.read_bytes() for patch in PATCHES)
                         + repr(OPTIONS).encode()).hexdigest()[:16]
    cache = Path.home() / ".cache" / "z502-c103-qemu" / key
    cache.mkdir(parents=True, exist_ok=True)
    src, obj = cache / "src", cache / "build"
    if src.exists():
        pinned_git(args.source, QEMU)
        pinned_git(args.zf, ZF)
    else:
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            stage = Path(tmp) / "src"
            prepare(args, stage)
            stage.rename(src)
    sync_board(src)
    obj.mkdir(exist_ok=True)
    if not (obj / "build.ninja").exists():
        subprocess.run([src / "configure", *OPTIONS], cwd=obj, check=True)
    subprocess.run(["ninja", "-C", obj, "-j", str(args.jobs), *TARGETS, COUNTER], check=True)
    verify_build(obj)
    args.build_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.build_dir) as tmp:
        for name in (*TARGETS, COUNTER):
            staged = Path(tmp) / Path(name).name
            shutil.copy2(obj / name, staged)
            staged.replace(args.build_dir / staged.name)
    print(f"Built in {obj}, published to {args.build_dir}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT.parent / "qemu-10.2.4")
    parser.add_argument("--zf", type=Path, default=ROOT.parent / "zf-qemu")
    parser.add_argument("--subprojects", type=Path, help="fallback local QEMU subprojects directory")
    parser.add_argument("--build-dir", type=Path, default=ROOT / ".local/build")
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args(argv)
    if not 1 <= args.jobs <= 64:
        parser.error("--jobs must be between 1 and 64")
    if sys.platform != "linux":
        parser.error("Run inside WSL/Linux with python3")
    try:
        build(args)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
