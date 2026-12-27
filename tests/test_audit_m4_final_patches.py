#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Unit tests for tools/audit_m4_final_patches.py (synthetic tempfile fixtures only)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

import audit_m4_final_patches as audit  # noqa: E402

CLEAN_BUILD_PY = """\
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
OVERLAY = ROOT / "qemu"
PATCHES = (
    OVERLAY / "z502-sd.patch",
    OVERLAY / "z502-sensorif-dump.patch",
    OVERLAY / "z502-he-still.patch",
)
"""

CLEAN_HE_FORWARD_INC = """\
static std::array<unsigned, 6> group_counts(unsigned w) {
    unsigned g = (w + 7) / 8, n = (g + 1) / 2, l = (n + 1) / 2;
    return {(l + 3) / 4, (n - l + 3) / 4, (g + 7) / 8, (g + 3) / 4, (g + 1) / 2, g};
}
static void encode_precinct(unsigned w) {
    unsigned sig_bytes = (w / 2 + 255) / 256;
    {
        auto ng = group_counts(w / 2);
        unsigned bits_5l = 0;
        for (unsigned j = 0; j < 6; j++) bits_5l += (ng[j] + 7) / 8;
        unsigned need = (bits_5l + 7) / 8;
        if (need > sig_bytes) sig_bytes = need;
    }
}
"""

CLEAN_SD_PATCH_WITH_G12 = """\
diff --git a/hw/arm/nikon-z63.c b/hw/arm/nikon-z63.c
--- a/hw/arm/nikon-z63.c
+++ b/hw/arm/nikon-z63.c
@@ -100,0 +101,12 @@
+/* NoC group 12 8-pair R/W window table covering DRAM and Z63_BUFFER_EXT */
+static const NocWindow z502_sd_g12_windows[] = {
+    { .bus_start = 0x00000000U, .size = 0x40000000U, .host = 0xa00000000ULL },
+    { .bus_start = 0x40000000U, .size = 0x40000000U, .host = 0x840000000ULL },
+    { .bus_start = 0x80000000U, .size = 0x40000000U, .host = 0x880000000ULL },
+    { .bus_start = 0xc0000000U, .size = 0x40000000U, .host = 0x8c0000000ULL },
+};
"""

CLEAN_SENSORIF_PATCH_11_WINDOWS = """\
diff --git a/hw/arm/nikon-z63.c b/hw/arm/nikon-z63.c
--- a/hw/arm/nikon-z63.c
+++ b/hw/arm/nikon-z63.c
@@ -1373,6 +1373,20 @@
+    if (NIKON_Z63(machine)->is_z502) {
+        if (cpu->env.pc != 0x40c07cb4ULL || size != 4 || (addr & 3)) {
+            return false;
+        }
+        static const struct { hwaddr base; hwaddr size; } ramdmp_win[11] = {
+            { 0x15080000ULL, 0x03c4ULL },
+            { 0x15081000ULL, 0x0200ULL },
+            { 0x15082000ULL, 0x0200ULL },
+            { 0x150c0000ULL, 0x0400ULL },
+            { 0x15100000ULL, 0x0400ULL },
+            { 0x15140000ULL, 0x0400ULL },
+            { 0x15180000ULL, 0x0400ULL },
+            { 0x15200000ULL, 0x0400ULL },
+            { 0x152c0000ULL, 0x0600ULL },
+            { 0x15440000ULL, 0x0400ULL },
+            { 0x15e20000ULL, 0x0500ULL },
+        };
+        return true;
+    }
"""

CLEAN_HE_STILL_PATCH = """\
diff --git a/hw/arm/nikon-z63-z9lab.c b/hw/arm/nikon-z63-z9lab.c
--- a/hw/arm/nikon-z63-z9lab.c
+++ b/hw/arm/nikon-z63-z9lab.c
@@ -10,0 +11,3 @@
+    fprintf(stderr, "Z502_HE_STILL frame=%u\\n", frame);
"""

CLEAN_SD_HEADER = """\
#ifndef HW_ARM_NIKON_Z502_SD_H
#define HW_ARM_NIKON_Z502_SD_H
#define Z502_SD_MAIN_BASE 0x17820000
#endif
"""


def _build_fixture(
    root: Path,
    *,
    build_py: str = CLEAN_BUILD_PY,
    sd_patch: str = CLEAN_SD_PATCH_WITH_G12,
    sensorif_patch: str = CLEAN_SENSORIF_PATCH_11_WINDOWS,
    he_still_patch: str = CLEAN_HE_STILL_PATCH,
    he_forward_inc: str | None = CLEAN_HE_FORWARD_INC,
    sd_header: str = CLEAN_SD_HEADER,
) -> Path:
    (root / "tools").mkdir(parents=True, exist_ok=True)
    (root / "qemu" / "hw" / "arm").mkdir(parents=True, exist_ok=True)
    (root / "tools" / "build.py").write_text(build_py, encoding="utf-8")
    (root / "qemu" / "z502-sd.patch").write_text(sd_patch, encoding="utf-8")
    (root / "qemu" / "z502-sensorif-dump.patch").write_text(sensorif_patch, encoding="utf-8")
    (root / "qemu" / "z502-he-still.patch").write_text(he_still_patch, encoding="utf-8")
    (root / "qemu" / "hw" / "arm" / "nikon-z502-sd.h").write_text(sd_header, encoding="utf-8")
    if he_forward_inc is not None:
        (root / "qemu" / "hw" / "arm" / "nikon-he-forward.inc").write_text(
            he_forward_inc, encoding="utf-8"
        )
    return root


class TestAuditM4FinalPatches(unittest.TestCase):
    def test_clean_repo_passes_default_and_strict(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _build_fixture(Path(td))
            rep_default = audit.audit_repo(repo, strict=False)
            rep_strict = audit.audit_repo(repo, strict=True)
            self.assertTrue(rep_default["ok"], rep_default)
            self.assertTrue(rep_strict["ok"], rep_strict)
            self.assertEqual(rep_strict["summary"]["failed"], 0)
            self.assertEqual(rep_strict["summary"]["warned"], 0)
            self.assertEqual(audit.main(["--repo", str(repo), "--strict"]), 0)

    def test_debug_marker_z502_he_fail_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            dirty_patch = CLEAN_HE_STILL_PATCH + '+    fprintf(stderr, "Z502_HE_FAIL rc=%d\\n", rc);\n'
            repo = _build_fixture(Path(td), he_still_patch=dirty_patch)
            rep = audit.audit_repo(repo)
            self.assertFalse(rep["ok"])
            chk = {c["id"]: c for c in rep["checks"]}["debug_markers"]
            self.assertEqual(chk["status"], "fail")
            self.assertEqual(chk["findings"][0]["marker"], "Z502_HE_FAIL")
            self.assertEqual(audit.main(["--repo", str(repo)]), 1)

    def test_all_other_debug_markers_rejected(self) -> None:
        for marker in ("Z502_151_REJECT", "Z502_151_CTRL_REJECT", "ZF_SD_G12", "DEBUG_TMP", "TODO_REMOVE"):
            with self.subTest(marker=marker):
                with tempfile.TemporaryDirectory() as td:
                    dirty_hdr = CLEAN_SD_HEADER + f"/* {marker} */\n"
                    repo = _build_fixture(Path(td), sd_header=dirty_hdr)
                    rep = audit.audit_repo(repo)
                    self.assertFalse(rep["ok"])
                    chk = {c["id"]: c for c in rep["checks"]}["debug_markers"]
                    self.assertEqual(chk["status"], "fail")
                    self.assertEqual(chk["findings"][0]["marker"], marker)

    def test_removed_diff_line_debug_marker_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cleanup_patch = (
                CLEAN_HE_STILL_PATCH
                + '-    fprintf(stderr, "Z502_HE_FAIL old debug\\n");\n'
            )
            repo = _build_fixture(Path(td), he_still_patch=cleanup_patch)
            rep = audit.audit_repo(repo, strict=True)
            self.assertTrue(rep["ok"], rep)

    def test_noc_group12_32bit_wraparound_rejected(self) -> None:
        wrapping_sd_patch = """\
diff --git a/hw/arm/nikon-z63.c b/hw/arm/nikon-z63.c
--- a/hw/arm/nikon-z63.c
+++ b/hw/arm/nikon-z63.c
@@ -100,0 +101,6 @@
+/* NoC group 12 window table with 32-bit overflow */
+static const NocWindow z502_sd_g12_windows[] = {
+    { .bus_start = 0xc0000000U, .size = 0x50000000U, .host = 0x8c0000000ULL },
+};
"""
        with tempfile.TemporaryDirectory() as td:
            repo = _build_fixture(Path(td), sd_patch=wrapping_sd_patch)
            rep = audit.audit_repo(repo)
            self.assertFalse(rep["ok"])
            chk = {c["id"]: c for c in rep["checks"]}["sd_noc_group12"]
            self.assertEqual(chk["status"], "fail")
            self.assertIn("32-bit wrap-around", chk["findings"][0]["error"])
            self.assertEqual(audit.main(["--repo", str(repo)]), 1)

    def test_build_py_missing_patch_rejected(self) -> None:
        bad_build_py = """\
from pathlib import Path
OVERLAY = Path("qemu")
PATCHES = (
    OVERLAY / "z502-sd.patch",
    OVERLAY / "z502-sensorif-dump.patch",
    OVERLAY / "z502-he-still.patch",
    OVERLAY / "z502-nonexistent.patch",
)
"""
        with tempfile.TemporaryDirectory() as td:
            repo = _build_fixture(Path(td), build_py=bad_build_py)
            rep = audit.audit_repo(repo)
            self.assertFalse(rep["ok"])
            chk = {c["id"]: c for c in rep["checks"]}["build_manifest"]
            self.assertEqual(chk["status"], "fail")
            self.assertTrue(any(f["patch"] == "z502-nonexistent.patch" for f in chk["findings"]))

    def test_build_py_duplicate_patch_rejected(self) -> None:
        dup_build_py = """\
from pathlib import Path
OVERLAY = Path("qemu")
PATCHES = (
    OVERLAY / "z502-sd.patch",
    OVERLAY / "z502-sd.patch",
    OVERLAY / "z502-sensorif-dump.patch",
    OVERLAY / "z502-he-still.patch",
)
"""
        with tempfile.TemporaryDirectory() as td:
            repo = _build_fixture(Path(td), build_py=dup_build_py)
            rep = audit.audit_repo(repo)
            self.assertFalse(rep["ok"])
            chk = {c["id"]: c for c in rep["checks"]}["build_manifest"]
            self.assertEqual(chk["status"], "fail")
            self.assertTrue(any(f["kind"] == "duplicate_patch" for f in chk["findings"]))

    def test_guest_writes_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            dirty_hdr = CLEAN_SD_HEADER + "/* temporary guest_writes hook */\n"
            repo = _build_fixture(Path(td), sd_header=dirty_hdr)
            rep = audit.audit_repo(repo)
            self.assertFalse(rep["ok"])
            chk = {c["id"]: c for c in rep["checks"]}["guest_writes"]
            self.assertEqual(chk["status"], "fail")
            self.assertEqual(audit.main(["--repo", str(repo)]), 1)

    def test_private_absolute_path_rejected(self) -> None:
        for sample in (r"/* F:\qwen3.8\secret\dump.bin */", "/* /home/alice/private/fw.bi */"):
            with self.subTest(sample=sample):
                with tempfile.TemporaryDirectory() as td:
                    dirty_hdr = CLEAN_SD_HEADER + sample + "\n"
                    repo = _build_fixture(Path(td), sd_header=dirty_hdr)
                    rep = audit.audit_repo(repo)
                    self.assertFalse(rep["ok"])
                    chk = {c["id"]: c for c in rep["checks"]}["private_paths"]
                    self.assertEqual(chk["status"], "fail")

    def test_missing_he_sig_bytes_fix_rejected(self) -> None:
        unfixed_he_inc = """\
static void encode_precinct(unsigned w) {
    unsigned sig_bytes = (w / 2 + 255) / 256;
}
"""
        with tempfile.TemporaryDirectory() as td:
            repo = _build_fixture(Path(td), he_forward_inc=unfixed_he_inc)
            rep = audit.audit_repo(repo)
            self.assertFalse(rep["ok"])
            chk = {c["id"]: c for c in rep["checks"]}["he_sig_bytes"]
            self.assertEqual(chk["status"], "fail")
            self.assertEqual(chk["w5600_expected"]["bits_5level"], 89)
            self.assertEqual(chk["w5600_expected"]["need_sig_bytes"], 12)

    def test_missing_sensorif_pc_gate_rejected(self) -> None:
        ungated_patch = """\
diff --git a/hw/arm/nikon-z63.c b/hw/arm/nikon-z63.c
--- a/hw/arm/nikon-z63.c
+++ b/hw/arm/nikon-z63.c
@@ -1373,6 +1373,5 @@
+    if (NIKON_Z63(machine)->is_z502) {
+        return true;
+    }
"""
        with tempfile.TemporaryDirectory() as td:
            repo = _build_fixture(Path(td), sensorif_patch=ungated_patch)
            rep = audit.audit_repo(repo)
            self.assertFalse(rep["ok"])
            chk = {c["id"]: c for c in rep["checks"]}["sensorif_pc_gate"]
            self.assertEqual(chk["status"], "fail")

    def test_strict_mode_fails_on_pending_sync_warnings(self) -> None:
        minimal_sd_patch = """\
diff --git a/hw/arm/nikon-z63.c b/hw/arm/nikon-z63.c
--- a/hw/arm/nikon-z63.c
+++ b/hw/arm/nikon-z63.c
@@ -1,1 +1,2 @@
+#include "hw/arm/nikon-z502-sd.h"
"""
        with tempfile.TemporaryDirectory() as td:
            repo = _build_fixture(Path(td), sd_patch=minimal_sd_patch)
            self.assertEqual(audit.main(["--repo", str(repo)]), 0)
            self.assertEqual(audit.main(["--repo", str(repo), "--strict"]), 1)

    def test_json_out_structure_and_fields(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _build_fixture(Path(td) / "repo")
            json_path = Path(td) / "out" / "audit.json"
            rc = audit.main(["--repo", str(repo), "--json-out", str(json_path), "--strict"])
            self.assertEqual(rc, 0)
            self.assertTrue(json_path.is_file())
            payload = json.loads(json_path.read_text(encoding="utf-8"))
            self.assertEqual(payload["schema"], audit.SCHEMA_VERSION)
            self.assertTrue(payload["ok"])
            self.assertTrue(payload["strict"])
            self.assertEqual(payload["summary"]["total_checks"], 7)
            self.assertEqual(payload["summary"]["passed"], 7)
            self.assertEqual(payload["summary"]["failed"], 0)
            self.assertIsInstance(payload["checks"], list)
            self.assertEqual(payload["violations"], [])
            self.assertEqual(payload["warnings"], [])


if __name__ == "__main__":
    unittest.main()
