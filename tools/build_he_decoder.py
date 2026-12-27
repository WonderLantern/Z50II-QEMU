#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Stage, patch, and build the standalone C++17 Nikon HE NEF decoder CLI.

Copies `nikon-he-public` into a staging/temporary directory without modifying
the reference source tree, patches `nikon_he_precinct_header.cpp` so
`out.lb_sig_bytes[lb]` is computed from each line-block's actual sub-band
group counts (`ceil(sum(ceil(ng/8))/8)`), and builds `tools/he_nef_decode_cli.cpp`.

For Nikon Z50II (`image_width = 5600`, `half_pass_W = 2800`), 5-level lift
line-blocks (LB 0/1/3) need 89 significance bits -> 12 bytes, whereas legacy
`compute_f20(2800) = (2800 + 255) / 256 = 11` bytes (88 bits). LB 2/4/5/6/7
need 88 bits -> 11 bytes. For Z8/Z9 (8256/8288), Z6III/Zf (6048), and DX
(5408), all 8 LBs remain identical to `compute_f20`.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from typing import Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_HE_PUBLIC_DIR = REPO_ROOT.parent / "ycx81-z8-qemu" / "qemu" / "nikon-he-public"
DEFAULT_CLI_SRC = REPO_ROOT / "tools" / "he_nef_decode_cli.cpp"
DEFAULT_OUT_PATH = REPO_ROOT / ".local" / "bin" / "he_nef_decode_cli"
DEFAULT_CXX = "g++"

TARGET_HEADER_CPP = "nikon_he_precinct_header.cpp"
PATCH_MARKER = "// [z502-c103-qemu patch: per-LB lb_sig_bytes v1]"

_ANCHOR_FN_RE = re.compile(
    r"^(?P<indent>[ \t]*)bool\s+parse_precinct_header\s*\(",
    flags=re.MULTILINE,
)

_OLD_SIG_ASSIGN_RE = re.compile(
    r"^(?P<indent>[ \t]*)out\.lb_sig_bytes\s*\[lb\]\s*=\s*static_cast<uint32_t>\s*\(\s*out\.f20\s*\)\s*;[ \t]*(?=\r?$)",
    flags=re.MULTILINE,
)

_PATCHED_SIG_ASSIGN_RE = re.compile(
    r"^[ \t]*out\.lb_sig_bytes\s*\[lb\]\s*=\s*compute_lb_sig_bytes\s*\(\s*image_width\s*/\s*2\s*,\s*lb\s*\)\s*;[ \t]*(?=\r?$)",
    flags=re.MULTILINE,
)

_HELPER_CPP = """\
// [z502-c103-qemu patch: per-LB lb_sig_bytes v1]
// Compute per-LB significance substream byte count from actual sub-band ng[].
// Matches nikon_he_subband_config.cpp: ceil(sum(ceil(ng/8)) / 8).
// Fixes Z50II w=5600 (half_pass_W=2800): LB 0/1/3 = 12 bytes (89 bits),
// LB 2/4/5/6/7 = 11 bytes (88 bits), while preserving Z8/Z9/Z6III/Zf/DX.
static inline uint32_t compute_lb_sig_bytes(int half_pass_width, int lb) {
    if (half_pass_width <= 0) {
        return 0;
    }
    const int ng_max = (half_pass_width + 7) / 8;
    const int ng_LL  = (half_pass_width + 3) / 4;
    const int n4     = (ng_max + 1) / 2;
    const int n5     = (n4 + 1) / 2;
    const int n_h5   = n4 - n5;
    int sig_bits = 0;
    if (lb == 0 || lb == 1 || lb == 3) {
        const int ng_5level[6] = {
            (n5 + 3) / 4,
            (n_h5 + 3) / 4,
            (ng_max + 7) / 8,
            (ng_max + 3) / 4,
            (ng_max + 1) / 2,
            ng_max,
        };
        for (int i = 0; i < 6; ++i) {
            sig_bits += (ng_5level[i] + 7) / 8;
        }
    } else if (lb == 2 || lb == 6) {
        sig_bits = (ng_LL + 7) / 8;
    } else if (lb == 4 || lb == 5 || lb == 7) {
        sig_bits = 2 * ((ng_max + 7) / 8);
    } else {
        return static_cast<uint32_t>(compute_f20(half_pass_width));
    }
    return static_cast<uint32_t>((sig_bits + 7) / 8);
}

"""


class BuildHeDecoderError(RuntimeError):
    """Base error for staging, patching, or building `he_nef_decode_cli`."""


class SourceValidationError(BuildHeDecoderError):
    """Raised when required source directories or files are missing."""


class PatchError(BuildHeDecoderError):
    """Raised when `nikon_he_precinct_header.cpp` has an unexpected format."""


class CompileError(BuildHeDecoderError):
    """Raised when the C++ compiler invocation fails."""


@dataclass(frozen=True)
class BuildPlan:
    staged_dir: Path
    patched_file: Path
    patch_applied: bool
    idempotent: bool
    cli_src: Path
    out_path: Path
    cxx: str
    command: list[str]
    he_cpp_files: list[Path]


def compute_f20_py(image_width: int) -> int:
    """Mirror `nikon_he::compute_f20(image_width / 2)`."""
    if image_width <= 0:
        raise ValueError(f"image_width must be positive, got {image_width}")
    half_pass_w = image_width // 2
    return (half_pass_w + 255) // 256


def compute_lb_sig_bytes_py(image_width: int) -> list[int]:
    """Mirror `compute_lb_sig_bytes(image_width / 2, lb)` for LB 0..7."""
    if image_width <= 0:
        raise ValueError(f"image_width must be positive, got {image_width}")
    half_pass_w = image_width // 2
    ng_max = (half_pass_w + 7) // 8
    ng_ll = (half_pass_w + 3) // 4
    n4 = (ng_max + 1) // 2
    n5 = (n4 + 1) // 2
    n_h5 = n4 - n5
    ng_5level = [
        (n5 + 3) // 4,
        (n_h5 + 3) // 4,
        (ng_max + 7) // 8,
        (ng_max + 3) // 4,
        (ng_max + 1) // 2,
        ng_max,
    ]
    sig_5level = (sum((ng + 7) // 8 for ng in ng_5level) + 7) // 8
    sig_ll = (((ng_ll + 7) // 8) + 7) // 8
    sig_1level = ((2 * ((ng_max + 7) // 8)) + 7) // 8
    return [
        sig_5level,  # LB 0
        sig_5level,  # LB 1
        sig_ll,      # LB 2
        sig_5level,  # LB 3
        sig_1level,  # LB 4
        sig_1level,  # LB 5
        sig_ll,      # LB 6
        sig_1level,  # LB 7
    ]


def patch_precinct_header_source(source: str) -> tuple[str, bool]:
    """Apply the per-LB `lb_sig_bytes` patch to `nikon_he_precinct_header.cpp`.

    Returns `(patched_source, changed)`. Calling this function again on an
    already-patched source is idempotent and returns `(source, False)`.
    Raises `PatchError` if the input does not match the expected structure.
    """
    has_marker = PATCH_MARKER in source
    has_patched_assign = bool(_PATCHED_SIG_ASSIGN_RE.search(source))
    old_matches = list(_OLD_SIG_ASSIGN_RE.finditer(source))

    if has_marker and has_patched_assign and not old_matches:
        return source, False

    if has_marker or has_patched_assign:
        raise PatchError(
            f"{TARGET_HEADER_CPP} appears partially patched or corrupted"
        )

    if len(old_matches) != 1:
        raise PatchError(
            f"expected exactly 1 legacy `out.lb_sig_bytes[lb] = static_cast<uint32_t>(out.f20);` "
            f"assignment in {TARGET_HEADER_CPP}, found {len(old_matches)}"
        )

    anchor_matches = list(_ANCHOR_FN_RE.finditer(source))
    if len(anchor_matches) != 1:
        raise PatchError(
            f"expected exactly 1 `bool parse_precinct_header(` definition in "
            f"{TARGET_HEADER_CPP}, found {len(anchor_matches)}"
        )

    # Preserve line endings (CRLF vs LF).
    eol = "\r\n" if "\r\n" in source else "\n"
    helper_block = _HELPER_CPP.replace("\n", eol)

    # Insert helper immediately before `bool parse_precinct_header(`.
    anchor = anchor_matches[0]
    with_helper = source[: anchor.start()] + helper_block + source[anchor.start() :]

    # Replace the single legacy assignment line.
    def _replace_assign(match: re.Match[str]) -> str:
        indent = match.group("indent")
        return f"{indent}out.lb_sig_bytes [lb] = compute_lb_sig_bytes(image_width / 2, lb);"

    patched, count = _OLD_SIG_ASSIGN_RE.subn(_replace_assign, with_helper, count=1)
    if count != 1:
        raise PatchError(f"failed to replace `out.lb_sig_bytes[lb]` in {TARGET_HEADER_CPP}")

    return patched, True


def validate_he_public_dir(he_public_dir: Path) -> list[Path]:
    """Validate `nikon-he-public` source directory and return sorted `nikon_he_*.cpp` files."""
    if not he_public_dir.exists():
        raise SourceValidationError(f"nikon-he-public directory not found: {he_public_dir}")
    if not he_public_dir.is_dir():
        raise SourceValidationError(f"nikon-he-public path is not a directory: {he_public_dir}")

    target_cpp = he_public_dir / TARGET_HEADER_CPP
    if not target_cpp.is_file():
        raise SourceValidationError(
            f"missing required source file {TARGET_HEADER_CPP} in {he_public_dir}"
        )

    cpp_files = sorted(p for p in he_public_dir.glob("nikon_he_*.cpp") if p.is_file())
    if not cpp_files:
        raise SourceValidationError(f"no nikon_he_*.cpp sources found in {he_public_dir}")
    return cpp_files


def stage_and_patch(he_public_dir: Path, stage_dir: Path) -> tuple[Path, bool, bool, list[Path]]:
    """Copy `nikon-he-public` into `stage_dir`, apply the patch, and verify idempotency.

    Never modifies `he_public_dir`. Returns `(patched_file, changed, idempotent, staged_cpp_files)`.
    """
    validate_he_public_dir(he_public_dir)

    src_resolved = he_public_dir.resolve()
    dst_resolved = stage_dir.resolve()
    if src_resolved == dst_resolved:
        raise SourceValidationError("staging directory must not be the same as --he-public-dir")
    try:
        dst_resolved.relative_to(src_resolved)
    except ValueError:
        pass
    else:
        raise SourceValidationError(
            "staging directory must not be nested inside --he-public-dir"
        )

    if stage_dir.exists():
        shutil.rmtree(stage_dir)
    shutil.copytree(he_public_dir, stage_dir)

    patched_file = stage_dir / TARGET_HEADER_CPP
    with patched_file.open("r", encoding="utf-8", newline="") as fh:
        original_text = fh.read()
    patched_text, changed = patch_precinct_header_source(original_text)
    if changed:
        with patched_file.open("w", encoding="utf-8", newline="") as fh:
            fh.write(patched_text)

    # Verify idempotency on the staged file.
    with patched_file.open("r", encoding="utf-8", newline="") as fh:
        recheck_src = fh.read()
    recheck_text, changed_again = patch_precinct_header_source(recheck_src)
    idempotent = (not changed_again) and (recheck_text == patched_text)
    if not idempotent:
        raise PatchError(f"idempotency verification failed for {patched_file}")

    staged_cpp_files = sorted(p for p in stage_dir.glob("nikon_he_*.cpp") if p.is_file())
    return patched_file, changed, idempotent, staged_cpp_files


def build_compile_command(
    *,
    cxx: str,
    staged_dir: Path,
    cli_src: Path,
    staged_cpp_files: Sequence[Path],
    out_path: Path,
) -> list[str]:
    """Assemble the `g++ -std=c++17 -O2 -Wall -Wextra` build command."""
    if not cxx.strip():
        raise SourceValidationError("--cxx compiler must not be empty")
    if not cli_src.is_file():
        raise SourceValidationError(f"CLI source file not found: {cli_src}")
    if not staged_cpp_files:
        raise SourceValidationError(f"no staged nikon_he_*.cpp files in {staged_dir}")

    return [
        cxx,
        "-std=c++17",
        "-O2",
        "-Wall",
        "-Wextra",
        f"-I{staged_dir}",
        str(cli_src),
        *(str(p) for p in staged_cpp_files),
        "-o",
        str(out_path),
    ]


def execute_build(
    *,
    he_public_dir: Path,
    out_path: Path,
    cxx: str = DEFAULT_CXX,
    cli_src: Path = DEFAULT_CLI_SRC,
    dry_run: bool = False,
    stage_only: Path | None = None,
) -> BuildPlan:
    """Stage, patch, and optionally compile `he_nef_decode_cli`."""
    if not cli_src.is_file():
        raise SourceValidationError(f"CLI source file not found: {cli_src}")

    if stage_only is not None:
        patched_file, changed, idempotent, staged_cpp_files = stage_and_patch(
            he_public_dir, stage_only
        )
        cmd = build_compile_command(
            cxx=cxx,
            staged_dir=stage_only,
            cli_src=cli_src,
            staged_cpp_files=staged_cpp_files,
            out_path=out_path,
        )
        return BuildPlan(
            staged_dir=stage_only,
            patched_file=patched_file,
            patch_applied=changed,
            idempotent=idempotent,
            cli_src=cli_src,
            out_path=out_path,
            cxx=cxx,
            command=cmd,
            he_cpp_files=staged_cpp_files,
        )

    with tempfile.TemporaryDirectory(prefix="nikon_he_stage_") as tmp_name:
        staged_dir = Path(tmp_name) / "nikon-he-public"
        patched_file, changed, idempotent, staged_cpp_files = stage_and_patch(
            he_public_dir, staged_dir
        )
        cmd = build_compile_command(
            cxx=cxx,
            staged_dir=staged_dir,
            cli_src=cli_src,
            staged_cpp_files=staged_cpp_files,
            out_path=out_path,
        )
        plan = BuildPlan(
            staged_dir=staged_dir,
            patched_file=patched_file,
            patch_applied=changed,
            idempotent=idempotent,
            cli_src=cli_src,
            out_path=out_path,
            cxx=cxx,
            command=cmd,
            he_cpp_files=staged_cpp_files,
        )
        if dry_run:
            return plan

        out_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            proc = subprocess.run(
                cmd,
                check=False,
                capture_output=True,
                text=True,
            )
        except OSError as exc:
            raise CompileError(f"failed to launch compiler `{cxx}`: {exc}") from exc

        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip()
            raise CompileError(
                f"compiler exited with status {proc.returncode}: {detail}"
            )
        if not out_path.is_file():
            raise CompileError(f"compiler succeeded but output binary is missing: {out_path}")

        return plan


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Copy nikon-he-public to a staging directory, patch lb_sig_bytes for "
            "Z50II w=5600, and compile tools/he_nef_decode_cli.cpp."
        )
    )
    parser.add_argument(
        "--he-public-dir",
        type=Path,
        default=DEFAULT_HE_PUBLIC_DIR,
        help="Path to reference nikon-he-public source directory (read-only).",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_OUT_PATH,
        help="Output path for the compiled he_nef_decode_cli executable.",
    )
    parser.add_argument(
        "--cxx",
        default=DEFAULT_CXX,
        help="C++17 compiler executable (default: g++).",
    )
    parser.add_argument(
        "--cli-src",
        type=Path,
        default=DEFAULT_CLI_SRC,
        help="Path to he_nef_decode_cli.cpp (default: tools/he_nef_decode_cli.cpp).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Stage, patch, verify idempotency, and print compile command without compiling.",
    )
    parser.add_argument(
        "--stage-only",
        type=Path,
        default=None,
        metavar="DIR",
        help="Copy and patch nikon-he-public into DIR and exit without compiling.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    try:
        plan = execute_build(
            he_public_dir=args.he_public_dir,
            out_path=args.out,
            cxx=args.cxx,
            cli_src=args.cli_src,
            dry_run=args.dry_run,
            stage_only=args.stage_only,
        )
    except BuildHeDecoderError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    z502_sig = compute_lb_sig_bytes_py(5600)
    cmd_str = " ".join(shlex.quote(tok) for tok in plan.command)
    mode = "stage-only" if args.stage_only is not None else ("dry-run" if args.dry_run else "build")
    print(f"mode: {mode}")
    print(f"patch_applied: {plan.patch_applied}")
    print(f"idempotent: {plan.idempotent}")
    print(f"z502_w5600_lb_sig_bytes: {z502_sig}")
    if args.stage_only is not None:
        print(f"staged_dir: {plan.staged_dir}")
    print(f"command: {cmd_str}")
    if mode == "build":
        print(f"output: {plan.out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
