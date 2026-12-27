# SPDX-License-Identifier: GPL-2.0-or-later
"""Self-contained zero-binary unit tests for tools/build_he_decoder.py."""

from __future__ import annotations

import contextlib
import hashlib
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import build_he_decoder as builder


SAMPLE_PRECINCT_HEADER_CPP = """\
#include "nikon_he_precinct_header.h"
#include <cstring>

namespace nikon_he {

bool parse_precinct_header(const uint8_t* data,
                           size_t data_size,
                           int image_width,
                           PrecinctSizes& out) {
    if (data_size < 19) return false;
    std::memset(&out, 0, sizeof(out));
    out.f20 = compute_f20(image_width / 2);
    size_t cursor = 12;
    for (int lb = 0; lb < kLineBlocksPerPrecinct; lb++) {
        if (cursor + 7 > data_size) return false;
        out.lb_sig_bytes [lb] = static_cast<uint32_t>(out.f20);
        cursor += 7 + out.lb_sig_bytes[lb];
    }
    return true;
}

}  // namespace nikon_he
"""


def _make_fake_he_public_dir(
    root: Path,
    *,
    header_cpp_text: str = SAMPLE_PRECINCT_HEADER_CPP,
    include_header_cpp: bool = True,
) -> Path:
    he_dir = root / "nikon-he-public"
    he_dir.mkdir(parents=True, exist_ok=True)
    (he_dir / "nikon_he_precinct_header.h").write_text(
        "#pragma once\nnamespace nikon_he { inline int compute_f20(int w) { return (w + 255) / 256; } }\n",
        encoding="utf-8",
    )
    (he_dir / "nikon_he_decode.cpp").write_text(
        "// stub decode unit\n", encoding="utf-8"
    )
    (he_dir / "nikon_he_subband_config.cpp").write_text(
        "// stub subband config unit\n", encoding="utf-8"
    )
    if include_header_cpp:
        (he_dir / builder.TARGET_HEADER_CPP).write_text(
            header_cpp_text, encoding="utf-8"
        )
    return he_dir


def _snapshot_tree(root: Path) -> dict[str, str]:
    snap: dict[str, str] = {}
    for p in sorted(root.rglob("*")):
        if p.is_file():
            rel = p.relative_to(root).as_posix()
            snap[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
    return snap


class TestBuildHeDecoder(unittest.TestCase):
    def setUp(self) -> None:
        tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(tmpdir.cleanup)
        self.root = Path(tmpdir.name)
        self.cli_src = self.root / "he_nef_decode_cli.cpp"
        self.cli_src.write_text("int main() { return 0; }\n", encoding="utf-8")

    def test_stage_and_patch_preserves_source_tree_unchanged(self) -> None:
        src_dir = _make_fake_he_public_dir(self.root)
        before = _snapshot_tree(src_dir)
        stage_dir = self.root / "staged"

        patched_file, changed, idempotent, staged_cpps = builder.stage_and_patch(
            src_dir, stage_dir
        )

        self.assertTrue(changed)
        self.assertTrue(idempotent)
        self.assertEqual(patched_file, stage_dir / builder.TARGET_HEADER_CPP)
        self.assertEqual(
            [p.name for p in staged_cpps],
            [
                "nikon_he_decode.cpp",
                "nikon_he_precinct_header.cpp",
                "nikon_he_subband_config.cpp",
            ],
        )

        # Source directory must be completely untouched.
        after = _snapshot_tree(src_dir)
        self.assertEqual(before, after)
        src_text = (src_dir / builder.TARGET_HEADER_CPP).read_text(encoding="utf-8")
        self.assertNotIn(builder.PATCH_MARKER, src_text)
        self.assertIn("static_cast<uint32_t>(out.f20)", src_text)

        # Staged file must carry the per-LB patch.
        staged_text = patched_file.read_text(encoding="utf-8")
        self.assertIn(builder.PATCH_MARKER, staged_text)
        self.assertIn("compute_lb_sig_bytes(image_width / 2, lb)", staged_text)
        self.assertNotIn("static_cast<uint32_t>(out.f20)", staged_text)

    def test_z502_w5600_and_other_widths_math_correctness(self) -> None:
        # Z50II w=5600 (half_pass_W=2800): LB 0/1/3 = 12 (89 bits), rest = 11 (88 bits).
        self.assertEqual(builder.compute_f20_py(5600), 11)
        self.assertEqual(
            builder.compute_lb_sig_bytes_py(5600),
            [12, 12, 11, 12, 11, 11, 11, 11],
        )

        # Other reference Nikon widths must remain identical to legacy compute_f20.
        for width, expected in (
            (8256, 17),  # Z8 / Z9 cropped
            (8288, 17),  # Z8 / Z9 full
            (6048, 12),  # Z6III / Zf
            (5408, 11),  # FX DX-crop
        ):
            self.assertEqual(builder.compute_f20_py(width), expected)
            self.assertEqual(
                builder.compute_lb_sig_bytes_py(width),
                [expected] * 8,
                f"unexpected per-LB change for width={width}",
            )

    def test_patch_is_idempotent_on_repeated_application(self) -> None:
        patched_once, changed_once = builder.patch_precinct_header_source(
            SAMPLE_PRECINCT_HEADER_CPP
        )
        self.assertTrue(changed_once)

        patched_twice, changed_twice = builder.patch_precinct_header_source(
            patched_once
        )
        self.assertFalse(changed_twice)
        self.assertEqual(patched_once, patched_twice)

        # Also verify staging from an already-patched source tree.
        src_dir = _make_fake_he_public_dir(self.root, header_cpp_text=patched_once)
        stage_dir = self.root / "staged_again"
        _, changed, idempotent, _ = builder.stage_and_patch(src_dir, stage_dir)
        self.assertFalse(changed)
        self.assertTrue(idempotent)

    def test_patch_preserves_crlf_line_endings(self) -> None:
        crlf_src = SAMPLE_PRECINCT_HEADER_CPP.replace("\n", "\r\n")
        patched, changed = builder.patch_precinct_header_source(crlf_src)
        self.assertTrue(changed)
        self.assertIn("\r\n", patched)
        # No stray bare LF should be introduced.
        self.assertNotIn("\n", patched.replace("\r\n", ""))

    def test_dry_run_assembles_expected_command_without_invoking_compiler(self) -> None:
        src_dir = _make_fake_he_public_dir(self.root)
        out_exe = self.root / ".local" / "bin" / "he_nef_decode_cli"

        stdout = io.StringIO()
        stderr = io.StringIO()
        with mock.patch.object(subprocess, "run") as mock_run:
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                rc = builder.main(
                    [
                        "--he-public-dir",
                        str(src_dir),
                        "--cli-src",
                        str(self.cli_src),
                        "--out",
                        str(out_exe),
                        "--cxx",
                        "clang++",
                        "--dry-run",
                    ]
                )

        self.assertEqual(rc, 0, stderr.getvalue())
        mock_run.assert_not_called()
        self.assertFalse(out_exe.exists())

        output = stdout.getvalue()
        self.assertIn("mode: dry-run", output)
        self.assertIn("patch_applied: True", output)
        self.assertIn("idempotent: True", output)
        self.assertIn("[12, 12, 11, 12, 11, 11, 11, 11]", output)
        for token in (
            "clang++",
            "-std=c++17",
            "-O2",
            "-Wall",
            "-Wextra",
            "he_nef_decode_cli.cpp",
            "nikon_he_precinct_header.cpp",
            "-o",
            "he_nef_decode_cli",
        ):
            self.assertIn(token, output)

    def test_stage_only_writes_patched_tree_without_compiling(self) -> None:
        src_dir = _make_fake_he_public_dir(self.root)
        stage_dir = self.root / "my_stage"
        out_exe = self.root / "out" / "he_nef_decode_cli"

        stdout = io.StringIO()
        with mock.patch.object(subprocess, "run") as mock_run:
            with contextlib.redirect_stdout(stdout):
                rc = builder.main(
                    [
                        "--he-public-dir",
                        str(src_dir),
                        "--cli-src",
                        str(self.cli_src),
                        "--out",
                        str(out_exe),
                        "--stage-only",
                        str(stage_dir),
                    ]
                )

        self.assertEqual(rc, 0)
        mock_run.assert_not_called()
        self.assertTrue((stage_dir / builder.TARGET_HEADER_CPP).is_file())
        staged_text = (stage_dir / builder.TARGET_HEADER_CPP).read_text(encoding="utf-8")
        self.assertIn(builder.PATCH_MARKER, staged_text)
        self.assertIn("mode: stage-only", stdout.getvalue())
        self.assertIn(f"-I{stage_dir}", stdout.getvalue())

    def test_negative_missing_he_public_dir_fails(self) -> None:
        missing_dir = self.root / "does_not_exist"
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            rc = builder.main(
                [
                    "--he-public-dir",
                    str(missing_dir),
                    "--cli-src",
                    str(self.cli_src),
                    "--dry-run",
                ]
            )
        self.assertEqual(rc, 1)
        self.assertIn("not found", stderr.getvalue())

    def test_negative_missing_precinct_header_cpp_fails(self) -> None:
        src_dir = _make_fake_he_public_dir(self.root, include_header_cpp=False)
        with self.assertRaises(builder.SourceValidationError) as ctx:
            builder.stage_and_patch(src_dir, self.root / "stage")
        self.assertIn(builder.TARGET_HEADER_CPP, str(ctx.exception))

    def test_negative_unknown_format_precinct_header_fails(self) -> None:
        unknown_cpp = "// completely unrelated file\nint foo() { return 42; }\n"
        src_dir = _make_fake_he_public_dir(self.root, header_cpp_text=unknown_cpp)
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            rc = builder.main(
                [
                    "--he-public-dir",
                    str(src_dir),
                    "--cli-src",
                    str(self.cli_src),
                    "--dry-run",
                ]
            )
        self.assertEqual(rc, 1)
        self.assertIn("legacy", stderr.getvalue())

    def test_negative_partially_patched_precinct_header_fails(self) -> None:
        corrupted = builder.PATCH_MARKER + "\n" + SAMPLE_PRECINCT_HEADER_CPP
        with self.assertRaises(builder.PatchError) as ctx:
            builder.patch_precinct_header_source(corrupted)
        self.assertIn("partially patched", str(ctx.exception))

    def test_negative_stage_dir_same_or_inside_source_rejected(self) -> None:
        src_dir = _make_fake_he_public_dir(self.root)
        with self.assertRaises(builder.SourceValidationError):
            builder.stage_and_patch(src_dir, src_dir)
        with self.assertRaises(builder.SourceValidationError):
            builder.stage_and_patch(src_dir, src_dir / "nested_stage")

    def test_build_mode_invokes_compiler_and_handles_failure(self) -> None:
        src_dir = _make_fake_he_public_dir(self.root)
        out_exe = self.root / "nested" / "bin" / "he_nef_decode_cli"

        captured_cmds: list[list[str]] = []

        def fake_success(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
            captured_cmds.append(cmd)
            out_idx = cmd.index("-o") + 1
            Path(cmd[out_idx]).write_text("fake-elf", encoding="utf-8")
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        with mock.patch.object(subprocess, "run", side_effect=fake_success):
            plan = builder.execute_build(
                he_public_dir=src_dir,
                out_path=out_exe,
                cxx="g++",
                cli_src=self.cli_src,
                dry_run=False,
            )

        self.assertEqual(len(captured_cmds), 1)
        self.assertEqual(captured_cmds[0][0], "g++")
        self.assertIn("-std=c++17", captured_cmds[0])
        self.assertTrue(out_exe.is_file())
        self.assertEqual(plan.out_path, out_exe)

        # Compiler non-zero exit must raise CompileError.
        out_fail = self.root / "nested" / "bin" / "he_nef_decode_cli_fail"
        failed_proc = subprocess.CompletedProcess(["g++"], 1, stdout="", stderr="syntax error")
        with mock.patch.object(subprocess, "run", return_value=failed_proc):
            with self.assertRaises(builder.CompileError) as ctx:
                builder.execute_build(
                    he_public_dir=src_dir,
                    out_path=out_fail,
                    cxx="g++",
                    cli_src=self.cli_src,
                    dry_run=False,
                )
        self.assertIn("syntax error", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
