#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Self-contained unit and integration tests for tools/m5_report_sanitizer.py."""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = REPO_ROOT / "tools"
for _p in (str(REPO_ROOT), str(TOOLS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import m5_regression_matrix as matrix
import m5_report_sanitizer as sanitizer


def _make_dirty_v11_payload(repo_root_win: str) -> dict[str, Any]:
    """Synthetic m5_v11_full_verify.py JSON containing host absolute paths."""
    scenario_counts = [
        ("1+1", 2, 2, 2),
        ("3+1", 4, 4, 4),
        ("15+3", 18, 18, 18),
        ("cancel", 0, 0, 0),
        ("early-full", 2, None, 1),
        ("wrap", 4, None, 2),
    ]
    scenario_summary: list[dict[str, Any]] = []
    scenarios_detail: dict[str, Any] = {}
    total_nef = 0

    for idx, (sc_name, nef_cnt, exact_nef, min_nef) in enumerate(scenario_counts, start=1):
        total_nef += nef_cnt
        sha_sample = f"{idx:02x}" * 32
        scenario_summary.append(
            {
                "scenario": sc_name,
                "pass": True,
                "status": "pass",
                "nef_count": nef_cnt,
                "expected_nef": exact_nef,
                "min_nef": min_nef,
                "jpg_count": 0,
                "max_jpg": 0,
                "sequence_contiguous": True,
                "unique_sha256_count": nef_cnt,
                "duplicate_hash_groups": 0,
                "errors": [],
            }
        )
        scenarios_detail[sc_name] = {
            "scenario": sc_name,
            "pass": True,
            "audit_ok": True,
            "sd_image": rf"{repo_root_win}\.local\runs\m5\{sc_name}\sd.img",
            "host_log": rf"C:\Users\alice\AppData\Local\Temp\z502_{sc_name}.log",
            "audit": {
                "pass": True,
                "nef_count": nef_cnt,
                "jpg_count": 0,
                "unique_sha256_count": nef_cnt,
                "duplicate_hashes": {},
                "sequence_contiguous": True,
                "sample_sha256": sha_sample,
                "source_dir": f"/mnt/f/qwen3.8/nikonea/z502-c103-qemu/.local/runs/m5/{sc_name}/DCIM",
                "external_ref": f"/home/alice/qemu-builds/z502_{sc_name}.bin",
                "errors": [],
            },
            "errors": [],
        }

    return {
        "schema": "z502-c103-m5-v11-full-verify/1",
        "M5_DOD_PASS": True,
        "pass": True,
        "out_dir": rf"{repo_root_win}\.local\runs\m5\v11_verify",
        "stock_modes_json": rf"{repo_root_win}\.local\runs\m5\stock_modes.json",
        "patched_modes_json": "/mnt/f/qwen3.8/nikonea/z502-c103-qemu/.local/runs/m5/patched_modes.json",
        "external_qemu_bin": "/home/alice/builds/qemu-system-arm",
        "external_mac_ref": "/Users/bob/Desktop/nikon_ref.nef",
        "external_win_ref": r"C:\Users\alice\Documents\capture_notes.txt",
        "stages": {
            "precapture_ladder": {
                "stage": "precapture_ladder",
                "pass": True,
                "total_nef": total_nef,
                "total_jpg": 0,
                "scenario_summary": scenario_summary,
                "scenarios": scenarios_detail,
                "errors": [],
            }
        },
        "errors": [],
    }


class TestM5ReportSanitizer(unittest.TestCase):
    """Unit and integration test suite for tools/m5_report_sanitizer.py."""

    def test_repo_internal_windows_and_wsl_paths_normalized_to_posix_relative(self) -> None:
        repo_win = r"F:\qwen3.8\nikonea\z502-c103-qemu"
        payload = {
            "win_backslash": r"F:\qwen3.8\nikonea\z502-c103-qemu\.local\runs\m5\report.json",
            "win_forward": "f:/qwen3.8/nikonea/z502-c103-qemu/tools/m5_v11_full_verify.py",
            "wsl_mount": "/mnt/f/qwen3.8/nikonea/z502-c103-qemu/.local/runs/m5/hud/view18.ppm",
            "dotdot_inside": r"F:\qwen3.8\nikonea\z502-c103-qemu\tools\..\.local\runs\m5\out.json",
            "repo_self": r"F:\qwen3.8\nikonea\z502-c103-qemu",
            "sibling_not_in_repo": r"F:\qwen3.8\nikonea\z502-c103-qemu-backup\secret.json",
        }
        sanitized, changes = sanitizer.sanitize_data(payload, repo_root=repo_win)

        self.assertEqual(sanitized["win_backslash"], ".local/runs/m5/report.json")
        self.assertEqual(sanitized["win_forward"], "tools/m5_v11_full_verify.py")
        self.assertEqual(sanitized["wsl_mount"], ".local/runs/m5/hud/view18.ppm")
        self.assertEqual(sanitized["dotdot_inside"], ".local/runs/m5/out.json")
        self.assertEqual(sanitized["repo_self"], ".")
        self.assertEqual(sanitized["sibling_not_in_repo"], "<REDACTED_PATH>/secret.json")
        self.assertEqual(len(changes), 6)

    def test_repo_internal_posix_tempdir_normalized(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo_dir = Path(td) / "z502_repo"
            target = repo_dir / ".local" / "runs" / "m5" / "summary.json"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("{}", encoding="utf-8")

            payload = {
                "inside": str(target.resolve()),
                "root": str(repo_dir.resolve()),
            }
            sanitized, changes = sanitizer.sanitize_data(payload, repo_root=repo_dir)

            self.assertEqual(sanitized["inside"], ".local/runs/m5/summary.json")
            self.assertEqual(sanitized["root"], ".")
            self.assertEqual(len(changes), 2)

    def test_external_windows_paths_redacted_with_basename(self) -> None:
        repo_win = r"F:\qwen3.8\nikonea\z502-c103-qemu"
        payload = {
            "user_file": r"C:\Users\Alice\Desktop\firmware_dump.bin",
            "forward_drive": "D:/work/logs/run_01.log",
            "trailing_slash": r"E:\Archive\captures\\",
            "bare_user_home": r"C:\Users\Alice\\",
            "bare_drive": r"C:\\",
        }
        sanitized, changes = sanitizer.sanitize_data(payload, repo_root=repo_win)

        self.assertEqual(sanitized["user_file"], "<REDACTED_PATH>/firmware_dump.bin")
        self.assertEqual(sanitized["forward_drive"], "<REDACTED_PATH>/run_01.log")
        self.assertEqual(sanitized["trailing_slash"], "<REDACTED_PATH>/captures")
        self.assertEqual(sanitized["bare_user_home"], "<REDACTED_PATH>")
        self.assertEqual(sanitized["bare_drive"], "<REDACTED_PATH>")
        self.assertEqual(len(changes), 5)

    def test_external_linux_macos_wsl_paths_redacted(self) -> None:
        repo_posix = "/workspace/z502-c103-qemu"
        payload = {
            "linux_home": "/home/alice/builds/qemu-system-arm",
            "macos_users": "/Users/bob/Documents/DSC_0001.NEF",
            "wsl_c": "/mnt/c/Users/Alice/AppData/out.json",
            "wsl_f": "/mnt/f/other_project/debug.ppm",
            "bare_home": "/home/alice/",
            "bare_users": "/Users/bob",
            "bare_mnt": "/mnt/d/",
        }
        sanitized, changes = sanitizer.sanitize_data(payload, repo_root=repo_posix)

        self.assertEqual(sanitized["linux_home"], "<REDACTED_PATH>/qemu-system-arm")
        self.assertEqual(sanitized["macos_users"], "<REDACTED_PATH>/DSC_0001.NEF")
        self.assertEqual(sanitized["wsl_c"], "<REDACTED_PATH>/out.json")
        self.assertEqual(sanitized["wsl_f"], "<REDACTED_PATH>/debug.ppm")
        self.assertEqual(sanitized["bare_home"], "<REDACTED_PATH>")
        self.assertEqual(sanitized["bare_users"], "<REDACTED_PATH>")
        self.assertEqual(sanitized["bare_mnt"], "<REDACTED_PATH>")
        self.assertEqual(len(changes), 7)

    def test_preserves_non_path_types_sha256_uri_and_is_idempotent(self) -> None:
        sha = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
        payload = {
            "pass": True,
            "failed": False,
            "count": 18,
            "ratio": 0.118,
            "empty": None,
            "sha256": sha,
            "prefixed_hash": f"sha256:{sha}",
            "relative_path": ".local/runs/m5/report.json",
            "already_redacted": "<REDACTED_PATH>/secret.bin",
            "uri": "z502://local/home/docs/report.json",
            "timestamp": "2026-12-25T23:30:00+09:00",
            "geometry": [5600, 3728],
        }
        sanitized, changes = sanitizer.sanitize_data(
            payload, repo_root=r"F:\qwen3.8\nikonea\z502-c103-qemu"
        )

        self.assertEqual(changes, [])
        self.assertEqual(sanitized, payload)
        self.assertIs(sanitized["pass"], True)
        self.assertIs(sanitized["failed"], False)
        self.assertIsNone(sanitized["empty"])
        self.assertEqual(sanitized["sha256"], sha)

        # Idempotency check on second pass
        sanitized_again, changes_again = sanitizer.sanitize_data(
            sanitized, repo_root=r"F:\qwen3.8\nikonea\z502-c103-qemu"
        )
        self.assertEqual(changes_again, [])
        self.assertEqual(sanitized_again, sanitized)

    def test_recursive_nested_structures_embedded_paths_and_dict_keys(self) -> None:
        repo_win = r"F:\qwen3.8\nikonea\z502-c103-qemu"
        payload = {
            "level1": [
                {
                    "cmd": (
                        r"python3 F:\qwen3.8\nikonea\z502-c103-qemu\tools\m5_plugin_audit.py "
                        r"--out C:\Users\Alice\out.json"
                    ),
                    "log_line": "failed to open /home/alice/work/sd.img: Permission denied",
                    "nested_list": [
                        [
                            "/mnt/f/qwen3.8/nikonea/z502-c103-qemu/docs/status.md",
                            "/Users/bob/tmp/capture.nef",
                            42,
                        ]
                    ],
                },
                {
                    r"C:\Users\Alice\key_file.nef": "sha256_deadbeef",
                },
            ]
        }
        sanitized, changes = sanitizer.sanitize_data(payload, repo_root=repo_win)

        item0 = sanitized["level1"][0]
        self.assertEqual(
            item0["cmd"],
            "python3 tools/m5_plugin_audit.py --out <REDACTED_PATH>/out.json",
        )
        self.assertEqual(
            item0["log_line"],
            "failed to open <REDACTED_PATH>/sd.img: Permission denied",
        )
        self.assertEqual(
            item0["nested_list"][0],
            ["docs/status.md", "<REDACTED_PATH>/capture.nef", 42],
        )
        self.assertIn("<REDACTED_PATH>/key_file.nef", sanitized["level1"][1])
        self.assertEqual(
            sanitized["level1"][1]["<REDACTED_PATH>/key_file.nef"],
            "sha256_deadbeef",
        )
        self.assertGreaterEqual(len(changes), 5)

    def test_paths_with_spaces_handled_cleanly(self) -> None:
        repo_win = r"F:\qwen3.8\nikonea\z502-c103-qemu"
        payload = {
            "external_spaces": r"C:\Users\Alice Smith\My Documents\Nikon Frame 01.NEF",
            "repo_spaces": r"F:\qwen3.8\nikonea\z502-c103-qemu\.local\my runs\report final.json",
        }
        sanitized, changes = sanitizer.sanitize_data(payload, repo_root=repo_win)

        self.assertEqual(sanitized["external_spaces"], "<REDACTED_PATH>/Nikon Frame 01.NEF")
        self.assertEqual(sanitized["repo_spaces"], ".local/my runs/report final.json")
        self.assertEqual(len(changes), 2)

    def test_cli_check_only_dirty_returns_1_without_modifying_file(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            in_file = Path(td) / "dirty.json"
            original_text = json.dumps(
                {"path": r"C:\Users\Alice\secret.json", "count": 3}, indent=2
            )
            in_file.write_text(original_text, encoding="utf-8")

            stderr_buf = io.StringIO()
            with contextlib.redirect_stderr(stderr_buf):
                rc = sanitizer.main(["--in", str(in_file), "--check-only"])

            self.assertEqual(rc, 1)
            self.assertEqual(in_file.read_text(encoding="utf-8"), original_text)
            self.assertIn("unsanitized", stderr_buf.getvalue().lower())

    def test_cli_check_only_clean_returns_0(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            in_file = Path(td) / "clean.json"
            in_file.write_text(
                json.dumps(
                    {
                        "path": ".local/runs/m5/report.json",
                        "external": "<REDACTED_PATH>/qemu-system-arm",
                        "sha256": "a" * 64,
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )

            rc = sanitizer.main(["--in", str(in_file), "--check-only"])
            self.assertEqual(rc, 0)

    def test_cli_write_new_file_and_in_place_mode(self) -> None:
        repo_win = r"F:\qwen3.8\nikonea\z502-c103-qemu"
        with tempfile.TemporaryDirectory() as td:
            in_file = Path(td) / "raw.json"
            out_file = Path(td) / "sub" / "sanitized.json"
            raw_obj = {
                "repo_artifact": rf"{repo_win}\.local\runs\m5\v11.json",
                "host_tmp": "/home/alice/tmp/debug.log",
                "sha256": "f" * 64,
            }
            in_file.write_text(json.dumps(raw_obj, indent=2), encoding="utf-8")

            # 1. Write to a new output file
            rc_new = sanitizer.main(
                [
                    "--in",
                    str(in_file),
                    "--out",
                    str(out_file),
                    "--repo-root",
                    repo_win,
                ]
            )
            self.assertEqual(rc_new, 0)
            self.assertTrue(out_file.is_file())
            out_data = json.loads(out_file.read_text(encoding="utf-8"))
            self.assertEqual(out_data["repo_artifact"], ".local/runs/m5/v11.json")
            self.assertEqual(out_data["host_tmp"], "<REDACTED_PATH>/debug.log")
            self.assertEqual(out_data["sha256"], "f" * 64)

            # 2. In-place overwrite (--out == --in)
            rc_inplace = sanitizer.main(
                [
                    "--in",
                    str(in_file),
                    "--out",
                    str(in_file),
                    "--repo-root",
                    repo_win,
                ]
            )
            self.assertEqual(rc_inplace, 0)
            self.assertEqual(json.loads(in_file.read_text(encoding="utf-8")), out_data)

            # 3. Verify --check-only passes on the in-place sanitized file
            rc_check = sanitizer.main(
                ["--in", str(in_file), "--repo-root", repo_win, "--check-only"]
            )
            self.assertEqual(rc_check, 0)

    def test_cli_missing_or_invalid_json_returns_nonzero(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            missing = Path(td) / "does_not_exist.json"
            bad = Path(td) / "bad.json"
            bad.write_text("{not valid json", encoding="utf-8")

            with contextlib.redirect_stderr(io.StringIO()):
                rc_missing = sanitizer.main(["--in", str(missing), "--check-only"])
                rc_bad = sanitizer.main(["--in", str(bad), "--check-only"])

            self.assertNotEqual(rc_missing, 0)
            self.assertNotEqual(rc_bad, 0)

    def test_integration_sanitized_v11_passes_regression_matrix_privacy_gate(self) -> None:
        repo_win = r"F:\qwen3.8\nikonea\z502-c103-qemu"
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            dirty_v11 = td_path / "v11_dirty.json"
            clean_v11 = td_path / "v11_clean.json"
            matrix_out = td_path / "matrix_summary.json"

            dirty_payload = _make_dirty_v11_payload(repo_win)
            dirty_v11.write_text(json.dumps(dirty_payload, indent=2), encoding="utf-8")

            # Before sanitization: m5_regression_matrix must flag privacy leaks
            dirty_report = matrix.aggregate_matrix(v11_json=dirty_v11, allow_partial=True)
            self.assertFalse(dirty_report["privacy_clean"])
            self.assertGreater(len(dirty_report["privacy_leaks"]), 0)
            self.assertFalse(dirty_report["pass"])

            # Sanitize via m5_report_sanitizer CLI
            rc_san = sanitizer.main(
                [
                    "--in",
                    str(dirty_v11),
                    "--out",
                    str(clean_v11),
                    "--repo-root",
                    repo_win,
                ]
            )
            self.assertEqual(rc_san, 0)
            self.assertEqual(
                sanitizer.main(["--in", str(clean_v11), "--repo-root", repo_win, "--check-only"]),
                0,
            )

            # Verify sanitized payload preserved SHA-256 and counts while normalizing paths
            clean_payload = json.loads(clean_v11.read_text(encoding="utf-8"))
            self.assertEqual(clean_payload["out_dir"], ".local/runs/m5/v11_verify")
            self.assertEqual(clean_payload["external_qemu_bin"], "<REDACTED_PATH>/qemu-system-arm")
            self.assertEqual(clean_payload["external_mac_ref"], "<REDACTED_PATH>/nikon_ref.nef")
            self.assertEqual(clean_payload["external_win_ref"], "<REDACTED_PATH>/capture_notes.txt")
            self.assertEqual(
                clean_payload["stages"]["precapture_ladder"]["scenarios"]["15+3"]["audit"]["sample_sha256"],
                "03" * 32,
            )

            # Feed sanitized v11 JSON directly into m5_regression_matrix CLI
            rc_matrix = matrix.main(
                [
                    "--v11-json",
                    str(clean_v11),
                    "--allow-partial",
                    "--json-out",
                    str(matrix_out),
                ]
            )
            self.assertEqual(rc_matrix, 0)
            matrix_report = json.loads(matrix_out.read_text(encoding="utf-8"))
            self.assertTrue(matrix_report["privacy_clean"])
            self.assertEqual(matrix_report["privacy_leaks"], [])
            self.assertTrue(matrix_report["pass"])
            self.assertEqual(matrix_report["verdict"], "DOD_PASS")
            self.assertEqual(matrix_report["gates"]["m5_precapture"]["status"], "PASS")
            self.assertEqual(matrix_report["gates"]["privacy"]["status"], "PASS")


if __name__ == "__main__":
    unittest.main()
