#!/usr/bin/env python3
"""Offline unit tests for z502-c103-qemu project tooling."""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "tools"))

import check_project  # noqa: E402
import dashboard  # noqa: E402
import github_search  # noqa: E402
import sync_upstreams  # noqa: E402
import verify_inputs  # noqa: E402
import workpack  # noqa: E402


class TestDashboard(unittest.TestCase):
    def test_compute_and_update_task(self) -> None:
        data = dashboard.load_roadmap(REPO_ROOT / "project" / "roadmap.json")
        stats = dashboard.compute_stats(data)
        self.assertGreater(stats["core"]["total"], 0)
        self.assertGreaterEqual(stats["overall"]["total"], stats["core"]["total"])

        with tempfile.TemporaryDirectory() as tmp:
            tmp_roadmap = Path(tmp) / "roadmap.json"
            tmp_html = Path(tmp) / "index.html"
            dashboard.save_roadmap(data, tmp_roadmap)
            loaded = dashboard.load_roadmap(tmp_roadmap)
            dashboard.update_task_status(loaded, "M0-5", "done", "unit test")
            dashboard.save_roadmap(loaded, tmp_roadmap)
            out = dashboard.export_html(tmp_roadmap, tmp_html, REPO_ROOT)
            self.assertTrue(out.exists())
            html_text = out.read_text(encoding="utf-8")
            self.assertIn("Nikon Z50II C1.03 QEMU", html_text)
            self.assertIn("M0-5", html_text)

    def test_invalid_status_rejected(self) -> None:
        data = dashboard.load_roadmap(REPO_ROOT / "project" / "roadmap.json")
        with self.assertRaises(ValueError):
            dashboard.update_task_status(data, "M0-1", "shipped")


class TestVerifyInputs(unittest.TestCase):
    def test_extract_and_verify_synthetic_nor(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            loader_bytes = b"L" * 64
            eg_bytes = b"E" * 128
            snor_bytes = b"S" * 96
            nor_bytes = bytearray(b"\xff" * 512)
            nor_bytes[0:64] = loader_bytes
            nor_bytes[64:192] = eg_bytes
            nor_bytes[256:352] = snor_bytes

            (root / "nor.bin").write_bytes(bytes(nor_bytes))
            (root / "eg.bi").write_bytes(eg_bytes)
            (root / "li.bi").write_bytes(b"I" * 32)
            (root / "ex.bi").write_bytes(b"X" * 32)

            def sha(b: bytes) -> str:
                return hashlib.sha256(b).hexdigest()

            identity = {
                "schema": "z502-c103-firmware-identity/1",
                "memory_map": {
                    "nor_total_bytes": 512,
                    "loader_nor_offset": "0x0",
                    "loader_length": 64,
                    "eg_nor_offset": "0x40",
                    "eg_length": 128,
                    "snor_user_nor_offset": "0x100",
                    "snor_user_length": 96,
                },
                "fixed_modules": {
                    "eg": {"size": 128, "sha256": sha(eg_bytes)},
                    "li": {"size": 32, "sha256": sha(b"I" * 32)},
                    "ex": {"size": 32, "sha256": sha(b"X" * 32)},
                    "loader": {"size": 64, "sha256": sha(loader_bytes)},
                },
                "private_unit_images": {"snor_user": {"expected_size": 96}},
            }
            local_cfg = {
                "inputs": {
                    "eg": "eg.bi",
                    "li": "li.bi",
                    "ex": "ex.bi",
                    "full_nor_backup": "nor.bin",
                    "loader": "out/loader.bin",
                    "snor_user": "out/snor_user.bin",
                }
            }
            id_path = root / "id.json"
            cfg_path = root / "cfg.json"
            id_path.write_text(json.dumps(identity), encoding="utf-8")
            cfg_path.write_text(json.dumps(local_cfg), encoding="utf-8")

            res = verify_inputs.verify_and_prepare(
                id_path, cfg_path, extract_nor=True, force=False, base_dir=root
            )
            self.assertTrue(res["ok"], res)
            self.assertEqual((root / "out/loader.bin").read_bytes(), loader_bytes)
            self.assertEqual((root / "out/snor_user.bin").read_bytes(), snor_bytes)

            # Corrupt loader and verify mismatch fails closed
            (root / "out/loader.bin").write_bytes(b"Z" * 64)
            res2 = verify_inputs.verify_and_prepare(
                id_path, cfg_path, extract_nor=False, force=False, base_dir=root
            )
            self.assertFalse(res2["ok"])


class TestCheckProject(unittest.TestCase):
    def test_forbidden_leak_detector(self) -> None:
        violations = check_project.check_forbidden_tracked_files(
            ["README.md", ".local/inputs/snor_user.bin", "foo/eg2295_0103d0.bi"]
        )
        self.assertEqual(len(violations), 3)

    def test_clean_paths_allowed(self) -> None:
        violations = check_project.check_forbidden_tracked_files(
            ["README.md", "docs/ROADMAP.md", "tools/dashboard.py", "dashboard/index.html"]
        )
        self.assertEqual(violations, [])


class TestSyncUpstreams(unittest.TestCase):
    def test_upstreams_manifest_loads(self) -> None:
        rows = sync_upstreams.run_check(
            REPO_ROOT / "config" / "upstreams.json",
            repo_root=REPO_ROOT,
            do_fetch=False,
            do_pull=False,
            online=False,
        )
        ids = {r["id"] for r in rows}
        self.assertIn("zf-qemu", ids)
        self.assertIn("z63-qemu", ids)
        self.assertIn("z8-qemu", ids)
        self.assertIn("ycx81-z8-qemu", ids)


class TestWorkpackAndSearch(unittest.TestCase):
    def test_chatgpt_workpack_is_clean_room_framed(self) -> None:
        data = dashboard.load_roadmap(REPO_ROOT / "project" / "roadmap.json")
        chosen, md = workpack.render_workpack(data, "M0-5", worker="chatgpt")
        self.assertEqual(chosen, "chatgpt")
        self.assertIn("GPL-2.0-or-later", md)
        self.assertIn("M0-5", md)
        self.assertNotIn("crack", md.lower())
        self.assertNotIn("bypass", md.lower())

    def test_github_query_builder(self) -> None:
        q = github_search.build_query("TIM10", "expeed7")
        self.assertIn("repo:WonderLantern/z63-qemu", q)
        self.assertIn("TIM10", q)


if __name__ == "__main__":
    unittest.main()
