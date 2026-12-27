#!/usr/bin/env python3
"""Verify Z50II C1.03 firmware inputs and extract loader/snor_user from full NOR."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_IDENTITY = REPO_ROOT / "config" / "firmware-c103.json"
DEFAULT_LOCAL_CONFIG = REPO_ROOT / ".local" / "config.json"


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def sha256_slice(path: Path, offset: int, length: int, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    remaining = length
    with path.open("rb") as f:
        f.seek(offset)
        while remaining > 0:
            chunk = f.read(min(chunk_size, remaining))
            if not chunk:
                raise EOFError(f"Unexpected EOF reading {path} at offset {hex(offset)}")
            h.update(chunk)
            remaining -= len(chunk)
    return h.hexdigest()


def resolve_path(base_dir: Path, raw: str) -> Path:
    p = Path(raw)
    return p if p.is_absolute() else (base_dir / p).resolve()


def extract_slice(src: Path, dst: Path, offset: int, length: int, force: bool = False) -> None:
    if dst.exists() and not force:
        raise FileExistsError(f"Refusing to overwrite existing file without --force: {dst}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    remaining = length
    with src.open("rb") as fin, dst.open("wb") as fout:
        fin.seek(offset)
        while remaining > 0:
            chunk = fin.read(min(1024 * 1024, remaining))
            if not chunk:
                raise EOFError(f"Unexpected EOF extracting from {src}")
            fout.write(chunk)
            remaining -= len(chunk)


def verify_and_prepare(
    identity_path: Path,
    local_config_path: Path,
    extract_nor: bool = False,
    force: bool = False,
    base_dir: Path | None = None,
) -> dict[str, Any]:
    identity = json.loads(identity_path.read_text(encoding="utf-8"))
    local_cfg = json.loads(local_config_path.read_text(encoding="utf-8"))
    root = base_dir or REPO_ROOT

    results: dict[str, Any] = {
        "ok": True,
        "modules": {},
        "nor": {},
        "reference_repos": {},
        "extracted": [],
        "errors": [],
    }

    inputs_cfg: dict[str, str] = local_cfg.get("inputs", {})
    fixed_modules: dict[str, dict[str, Any]] = identity["fixed_modules"]
    mem_map = identity["memory_map"]

    # 1. Check reference repos
    for name, rel in local_cfg.get("reference_repos", {}).items():
        p = resolve_path(root, rel)
        exists = p.exists()
        results["reference_repos"][name] = {"path": str(p), "exists": exists}

    # 2. Check full NOR backup & optional extraction first (so loader/snor_user can be verified right after)
    nor_raw = inputs_cfg.get("full_nor_backup")
    if nor_raw:
        nor_path = resolve_path(root, nor_raw)
        if not nor_path.exists():
            results["nor"] = {"exists": False, "path": str(nor_path)}
            results["errors"].append(f"Missing full_nor_backup: {nor_path}")
            results["ok"] = False
        else:
            nor_size = nor_path.stat().st_size
            expected_nor_size = int(mem_map["nor_total_bytes"])
            loader_off = int(mem_map["loader_nor_offset"], 16)
            loader_len = int(mem_map["loader_length"])
            eg_off = int(mem_map["eg_nor_offset"], 16)
            eg_len = int(mem_map["eg_length"])
            snor_off = int(mem_map["snor_user_nor_offset"], 16)
            snor_len = int(mem_map["snor_user_length"])

            size_ok = nor_size == expected_nor_size
            loader_sha = sha256_slice(nor_path, loader_off, loader_len) if size_ok else ""
            eg_sha = sha256_slice(nor_path, eg_off, eg_len) if size_ok else ""
            loader_ok = loader_sha == fixed_modules["loader"]["sha256"]
            eg_ok = eg_sha == fixed_modules["eg"]["sha256"]

            results["nor"] = {
                "exists": True,
                "path": str(nor_path),
                "size": nor_size,
                "size_ok": size_ok,
                "embedded_loader_ok": loader_ok,
                "embedded_eg_ok": eg_ok,
                "snor_user_offset": hex(snor_off),
                "snor_user_length": snor_len,
            }
            if not (size_ok and loader_ok and eg_ok):
                results["ok"] = False
                results["errors"].append(
                    f"NOR validation failed: size_ok={size_ok}, loader_ok={loader_ok}, eg_ok={eg_ok}"
                )
            elif extract_nor:
                loader_dst = resolve_path(root, inputs_cfg["loader"])
                snor_dst = resolve_path(root, inputs_cfg["snor_user"])
                for label, dst, off, length in [
                    ("loader", loader_dst, loader_off, loader_len),
                    ("snor_user", snor_dst, snor_off, snor_len),
                ]:
                    if dst.exists() and not force:
                        results["extracted"].append({"name": label, "path": str(dst), "action": "kept_existing"})
                    else:
                        extract_slice(nor_path, dst, off, length, force=force)
                        results["extracted"].append({"name": label, "path": str(dst), "action": "extracted"})

    # 3. Verify fixed firmware modules
    for key, spec in fixed_modules.items():
        raw = inputs_cfg.get(key)
        if not raw:
            results["modules"][key] = {"status": "missing_config"}
            if key not in ("bootrom",):
                results["ok"] = False
                results["errors"].append(f"Missing config key inputs.{key}")
            continue
        p = resolve_path(root, raw)
        if not p.exists():
            results["modules"][key] = {"status": "missing_file", "path": str(p)}
            results["ok"] = False
            results["errors"].append(f"Missing module {key}: {p}")
            continue
        actual_size = p.stat().st_size
        actual_sha = sha256_file(p)
        ok = actual_size == spec["size"] and actual_sha == spec["sha256"]
        results["modules"][key] = {
            "status": "ok" if ok else "mismatch",
            "path": str(p),
            "size": actual_size,
            "expected_size": spec["size"],
            "sha256_prefix": actual_sha[:16],
        }
        if not ok:
            results["ok"] = False
            results["errors"].append(
                f"Module {key} mismatch: size {actual_size}/{spec['size']}, sha256 {actual_sha[:16]} != {spec['sha256'][:16]}"
            )

    # 4. Verify private SNOR_USER existence & exact length (never hash-pin or leak unit bytes)
    snor_raw = inputs_cfg.get("snor_user")
    if snor_raw:
        snor_p = resolve_path(root, snor_raw)
        expected_snor = int(identity["private_unit_images"]["snor_user"]["expected_size"])
        if not snor_p.exists():
            results["modules"]["snor_user"] = {"status": "missing_file", "path": str(snor_p)}
            results["ok"] = False
            results["errors"].append(f"Missing snor_user (run with --extract-nor): {snor_p}")
        else:
            sz = snor_p.stat().st_size
            ok = sz == expected_snor
            results["modules"]["snor_user"] = {
                "status": "ok" if ok else "size_mismatch",
                "path": str(snor_p),
                "size": sz,
                "expected_size": expected_snor,
                "private_unit_data": True,
            }
            if not ok:
                results["ok"] = False
                results["errors"].append(f"snor_user size mismatch: {sz} != {expected_snor}")

    return results


def print_human(res: dict[str, Any]) -> None:
    print("=== Z50II C1.03 Input Verification ===")
    for k, v in res["modules"].items():
        status = v["status"].upper()
        extra = f" ({v.get('size', 0):,} B)" if "size" in v else ""
        if v.get("sha256_prefix"):
            extra += f" sha256={v['sha256_prefix']}..."
        elif v.get("private_unit_data"):
            extra += " [private unit data, hash omitted]"
        print(f"  [{status:13s}] {k:10s}{extra}")
    if res.get("nor"):
        n = res["nor"]
        nstat = "OK" if (n.get("size_ok") and n.get("embedded_loader_ok") and n.get("embedded_eg_ok")) else "FAIL"
        print(
            f"  [{nstat:13s}] full_nor   ({n.get('size', 0):,} B, loader={n.get('embedded_loader_ok')}, eg={n.get('embedded_eg_ok')})"
        )
    if res.get("extracted"):
        print("\nNOR Extraction:")
        for item in res["extracted"]:
            print(f"  - {item['name']}: {item['action']} -> {item['path']}")
    if res.get("reference_repos"):
        print("\nReference Repos:")
        for k, v in res["reference_repos"].items():
            mark = "OK" if v["exists"] else "MISSING"
            print(f"  [{mark:7s}] {k:14s} -> {v['path']}")
    if res["errors"]:
        print("\nErrors:")
        for err in res["errors"]:
            print(f"  ! {err}")
    print(f"\nOverall: {'PASS' if res['ok'] else 'FAIL'}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify C1.03 firmware inputs and extract NOR slices.")
    parser.add_argument("--identity", type=Path, default=DEFAULT_IDENTITY, help="Path to firmware-c103.json")
    parser.add_argument("--config", type=Path, default=DEFAULT_LOCAL_CONFIG, help="Path to local config JSON")
    parser.add_argument("--extract-nor", action="store_true", help="Extract loader and snor_user from full NOR")
    parser.add_argument("--force", action="store_true", help="Allow overwriting already extracted files")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Print JSON output")
    args = parser.parse_args(argv)

    if not args.config.exists():
        print(f"ERROR: Local config not found: {args.config}", file=sys.stderr)
        print("Copy config/local.example.json to .local/config.json first.", file=sys.stderr)
        return 2

    res = verify_and_prepare(
        identity_path=args.identity,
        local_config_path=args.config,
        extract_nor=args.extract_nor,
        force=args.force,
    )
    if args.as_json:
        print(json.dumps(res, indent=2, ensure_ascii=False))
    else:
        print_human(res)
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
