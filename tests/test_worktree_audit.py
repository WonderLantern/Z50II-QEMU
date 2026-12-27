#!/usr/bin/env python3
"""Offline unit tests for tools/worktree_audit.py."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Sequence

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "tools"))

import worktree_audit  # noqa: E402


def _cp(
    args: Sequence[str],
    returncode: int = 0,
    stdout: str = "",
    stderr: str = "",
) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(
        args=["git", *args],
        returncode=returncode,
        stdout=stdout,
        stderr=stderr,
    )


class TestWorktreeAuditUnit(unittest.TestCase):
    def test_readonly_git_guard_blocks_mutating_commands(self) -> None:
        cwd = Path(".")
        for blocked in (
            ["worktree", "remove", "/tmp/wt"],
            ["worktree", "prune"],
            ["worktree", "add", "/tmp/wt"],
            ["branch", "-D", "feat"],
            ["clean", "-fdx"],
            ["reset", "--hard"],
        ):
            with self.assertRaises(ValueError, msg=f"Should block {blocked}"):
                worktree_audit.run_git_readonly(blocked, cwd)

    def test_is_ignored_local_path(self) -> None:
        self.assertTrue(worktree_audit.is_ignored_local_path(".local"))
        self.assertTrue(worktree_audit.is_ignored_local_path(".local/"))
        self.assertTrue(worktree_audit.is_ignored_local_path(".local/cache.json"))
        self.assertTrue(worktree_audit.is_ignored_local_path("sub/.local/tmp.txt"))
        self.assertTrue(worktree_audit.is_ignored_local_path("config.local"))
        self.assertFalse(worktree_audit.is_ignored_local_path("tools/worktree_audit.py"))
        self.assertFalse(worktree_audit.is_ignored_local_path("local_notes.txt"))
        self.assertFalse(worktree_audit.is_ignored_local_path(".gitignore"))

    def test_parse_status_porcelain_ignores_only_untracked_local(self) -> None:
        status_out = "\n".join(
            [
                "?? .local/firmware.bin",
                "?? settings.local",
                "?? scratch.py",
                " M tools/build.py",
                "!! build/output.o",
            ]
        )
        dirty, ignored = worktree_audit.parse_status_porcelain(status_out)
        self.assertEqual(ignored, [".local/firmware.bin", "settings.local"])
        self.assertEqual(
            dirty,
            [
                {"status": "??", "path": "scratch.py"},
                {"status": " M", "path": "tools/build.py"},
            ],
        )

    def test_mocked_audit_classifications_and_ps1_safety(self) -> None:
        main_path = "/repos/z502-c103-qemu"
        safe_merged_path = "/repos/z502-c103-m1-done"
        safe_cherry_path = "/repos/z502-c103-m2-cherry"
        dirty_path = "/repos/z502-c103-m2-3b"
        unmerged_path = "/repos/z502-c103-m3-wip"
        keep_path = "/repos/z502-c103-m4-keep"

        porcelain = "\n".join(
            [
                f"worktree {main_path}",
                "HEAD 1111111111111111111111111111111111111111",
                "branch refs/heads/main",
                "",
                f"worktree {safe_merged_path}",
                "HEAD 2222222222222222222222222222222222222222",
                "branch refs/heads/m1-done",
                "",
                f"worktree {safe_cherry_path}",
                "HEAD 3333333333333333333333333333333333333333",
                "branch refs/heads/m2-cherry",
                "",
                f"worktree {dirty_path}",
                "HEAD 4444444444444444444444444444444444444444",
                "branch refs/heads/m2-3b",
                "",
                f"worktree {unmerged_path}",
                "HEAD 5555555555555555555555555555555555555555",
                "branch refs/heads/m3-wip",
                "",
                f"worktree {keep_path}",
                "HEAD 6666666666666666666666666666666666666666",
                "branch refs/heads/m4-keep",
                "",
            ]
        )

        def mock_runner(args: Sequence[str], cwd: Path) -> subprocess.CompletedProcess[str]:
            cmd = list(args)
            cwd_str = cwd.as_posix()
            if cmd == ["rev-parse", "--show-toplevel"]:
                return _cp(cmd, stdout=main_path + "\n")
            if cmd[:2] == ["rev-parse", "--verify"]:
                return _cp(cmd, stdout="1111111111111111111111111111111111111111\n")
            if cmd == ["worktree", "list", "--porcelain"]:
                return _cp(cmd, stdout=porcelain)
            if cmd[:2] == ["status", "--porcelain=v1"]:
                if cwd_str.endswith("z502-c103-m1-done"):
                    return _cp(cmd, stdout="?? .local/temp.log\n")
                if cwd_str.endswith("z502-c103-m2-cherry"):
                    return _cp(cmd, stdout="")
                if cwd_str.endswith("z502-c103-m2-3b"):
                    return _cp(cmd, stdout=" M qemu/hw/arm/nikon_z502.c\n")
                if cwd_str.endswith("z502-c103-m3-wip"):
                    return _cp(cmd, stdout="")
                if cwd_str.endswith("z502-c103-m4-keep"):
                    return _cp(cmd, stdout="")
            if cmd[:2] == ["merge-base", "--is-ancestor"]:
                target = cmd[2]
                if target in ("refs/heads/m1-done", "refs/heads/m2-3b", "refs/heads/m4-keep"):
                    return _cp(cmd, returncode=0)
                return _cp(cmd, returncode=1)
            if cmd[0] == "cherry":
                target = cmd[2]
                if target == "refs/heads/m2-cherry":
                    return _cp(cmd, stdout="- 3333333333333333333333333333333333333333\n")
                if target == "refs/heads/m3-wip":
                    return _cp(cmd, stdout="+ 5555555555555555555555555555555555555555\n")
            if cmd[0] == "log":
                return _cp(
                    cmd,
                    stdout="5555555555555555555555555555555555555555\tWIP: unmerged work\n",
                )
            raise AssertionError(f"Unexpected git invocation: {cmd} in {cwd}")

        report = worktree_audit.audit_worktrees(
            Path(main_path),
            base_ref="main",
            keep_patterns=["*m4-keep*"],
            runner=mock_runner,
        )

        by_path = {w["path"]: w for w in report["worktrees"]}
        self.assertEqual(by_path[main_path]["classification"], "main_worktree")
        self.assertEqual(by_path[safe_merged_path]["classification"], "safe_to_prune")
        self.assertEqual(by_path[safe_merged_path]["merge_status"], "merged_ancestor")
        self.assertEqual(by_path[safe_merged_path]["ignored_local_entries"], [".local/temp.log"])
        self.assertEqual(by_path[safe_cherry_path]["classification"], "safe_to_prune")
        self.assertEqual(by_path[safe_cherry_path]["merge_status"], "patch_equivalent")
        self.assertEqual(by_path[dirty_path]["classification"], "dirty_protected")
        self.assertTrue(by_path[dirty_path]["is_dirty"])
        self.assertEqual(by_path[unmerged_path]["classification"], "unmerged_protected")
        self.assertEqual(len(by_path[unmerged_path]["unmerged_commits"]), 1)
        self.assertEqual(by_path[keep_path]["classification"], "keep_protected")
        self.assertEqual(by_path[keep_path]["matched_keep_patterns"], ["*m4-keep*"])

        self.assertEqual(report["summary"]["safe_to_prune"], 2)
        self.assertEqual(report["summary"]["dirty_protected"], 1)
        self.assertEqual(report["summary"]["unmerged_protected"], 1)
        self.assertEqual(report["summary"]["keep_protected"], 1)

        ps1 = worktree_audit.render_prune_ps1(report)
        self.assertIn("人工复核", ps1)
        self.assertIn(f"git worktree remove '{safe_merged_path}'", ps1)
        self.assertIn(f"git worktree remove '{safe_cherry_path}'", ps1)
        self.assertNotIn(dirty_path, ps1)
        self.assertNotIn(unmerged_path, ps1)
        self.assertNotIn(keep_path, ps1)
        self.assertNotIn(main_path, ps1)
        self.assertNotIn("--force", ps1)

        md = worktree_audit.render_markdown_report(report)
        self.assertIn("`base`", md)
        self.assertIn("`non_main` | 5", md)
        self.assertIn("`safe_to_prune` | 2", md)
        self.assertIn("`dirty_protected` | 1", md)
        self.assertIn("`unmerged_protected` | 1", md)
        self.assertIn("`keep_protected` | 1", md)
        self.assertIn("WARNING (`dirty_protected`)", md)
        self.assertIn("### `dirty_protected` (1)", md)
        self.assertIn("### `unmerged_protected` (1)", md)
        self.assertIn("### `keep_protected` (1)", md)
        self.assertIn("### `safe_to_prune` (2)", md)
        self.assertIn("| Branch | Path | Classification | Reasons |", md)
        self.assertIn("`m2-3b`", md)
        self.assertIn("qemu/hw/arm/nikon_z502.c", md)
        self.assertIn("uncommitted/untracked non-.local item(s)", md)
        self.assertIn("`m3-wip`", md)
        self.assertIn("1 commit(s) not merged into main", md)
        self.assertIn("`m4-keep`", md)
        self.assertIn("matched --keep-pattern: *m4-keep*", md)
        self.assertIn("`m1-done`", md)
        self.assertIn("`m2-cherry`", md)
        self.assertIn("all commits are patch-equivalent in base_ref", md)
        self.assertNotIn("git worktree remove", md)

    def test_render_markdown_report_omits_dirty_warning_when_clean(self) -> None:
        clean_report = {
            "generated_at": "2026-12-24T00:00:00+00:00",
            "read_only": True,
            "repo_root": "/repos/main",
            "base_ref": "main",
            "base_commit": "111111111111",
            "keep_patterns": [],
            "summary": {
                "total_worktrees": 2,
                "non_main_worktrees": 1,
                "safe_to_prune": 1,
                "dirty_protected": 0,
                "unmerged_protected": 0,
                "keep_protected": 0,
            },
            "worktrees": [
                {
                    "path": "/repos/safe-wt",
                    "branch": "feat-clean",
                    "is_main": False,
                    "is_dirty": False,
                    "dirty_entries": [],
                    "classification": "safe_to_prune",
                    "reasons": ["commit is an ancestor of base_ref"],
                }
            ],
            "safe_to_prune": [
                {
                    "path": "/repos/safe-wt",
                    "branch": "feat-clean",
                    "is_main": False,
                    "is_dirty": False,
                    "dirty_entries": [],
                    "classification": "safe_to_prune",
                    "reasons": ["commit is an ancestor of base_ref"],
                }
            ],
            "dirty_protected": [],
            "unmerged_protected": [],
            "keep_protected": [],
        }
        md = worktree_audit.render_markdown_report(clean_report)
        self.assertNotIn("WARNING (`dirty_protected`)", md)
        self.assertIn("### `dirty_protected` (0)", md)
        self.assertIn("### `safe_to_prune` (1)", md)
        self.assertIn("`feat-clean`", md)

    def test_cli_md_out_cooperates_with_json_and_ps1_offline(self) -> None:
        from unittest import mock

        sample_report = {
            "schema": worktree_audit.SCHEMA_VERSION,
            "generated_at": "2026-12-24T00:00:00+00:00",
            "read_only": True,
            "repo_root": "/repos/main",
            "base_ref": "main",
            "base_commit": "111111111111",
            "keep_patterns": ["*keep*"],
            "summary": {
                "total_worktrees": 5,
                "non_main_worktrees": 4,
                "safe_to_prune": 1,
                "dirty_protected": 1,
                "unmerged_protected": 1,
                "keep_protected": 1,
            },
            "main_worktree": {"path": "/repos/main", "is_main": True},
            "worktrees": [
                {
                    "path": "/repos/main",
                    "branch": "main",
                    "is_main": True,
                    "classification": "main_worktree",
                    "reasons": ["main repository worktree is always protected"],
                },
                {
                    "path": "/repos/wt-safe",
                    "head": "222222222222",
                    "branch": "feat-safe",
                    "is_main": False,
                    "is_dirty": False,
                    "dirty_entries": [],
                    "merge_status": "merged_ancestor",
                    "classification": "safe_to_prune",
                    "reasons": ["commit is an ancestor of base_ref"],
                },
                {
                    "path": "/repos/wt-dirty",
                    "head": "333333333333",
                    "branch": "feat-dirty",
                    "is_main": False,
                    "is_dirty": True,
                    "dirty_entries": [{"status": " M", "path": "README.md"}],
                    "merge_status": "merged_ancestor",
                    "classification": "dirty_protected",
                    "reasons": ["1 uncommitted/untracked non-.local item(s)"],
                },
                {
                    "path": "/repos/wt-unmerged",
                    "head": "444444444444",
                    "branch": "feat-unmerged",
                    "is_main": False,
                    "is_dirty": False,
                    "dirty_entries": [],
                    "merge_status": "unmerged",
                    "classification": "unmerged_protected",
                    "reasons": ["1 commit(s) not merged into main"],
                },
                {
                    "path": "/repos/wt-keep",
                    "head": "555555555555",
                    "branch": "feat-keep",
                    "is_main": False,
                    "is_dirty": False,
                    "dirty_entries": [],
                    "merge_status": "merged_ancestor",
                    "classification": "keep_protected",
                    "reasons": ["matched --keep-pattern: *keep*"],
                },
            ],
            "safe_to_prune": [],
            "dirty_protected": [],
            "unmerged_protected": [],
            "keep_protected": [],
        }
        for key in ("safe_to_prune", "dirty_protected", "unmerged_protected", "keep_protected"):
            sample_report[key] = [
                w for w in sample_report["worktrees"] if w["classification"] == key
            ]

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "reports"
            json_out = out_dir / "audit.json"
            md_out = out_dir / "audit.md"
            ps1_out = out_dir / "prune.ps1"

            with mock.patch.object(worktree_audit, "audit_worktrees", return_value=sample_report):
                rc = worktree_audit.main(
                    [
                        "--repo",
                        "/repos/main",
                        "--json-out",
                        str(json_out),
                        "--md-out",
                        str(md_out),
                        "--emit-ps1",
                        str(ps1_out),
                        "--keep-pattern",
                        "*keep*",
                    ]
                )

            self.assertEqual(rc, 0)
            self.assertTrue(json_out.exists())
            self.assertTrue(md_out.exists())
            self.assertTrue(ps1_out.exists())

            md_text = md_out.read_text(encoding="utf-8")
            self.assertIn("WARNING (`dirty_protected`)", md_text)
            self.assertIn("`feat-safe`", md_text)
            self.assertIn("`feat-dirty`", md_text)
            self.assertIn("`feat-unmerged`", md_text)
            self.assertIn("`feat-keep`", md_text)
            self.assertIn("README.md", md_text)

            ps1_text = ps1_out.read_text(encoding="utf-8")
            self.assertIn("/repos/wt-safe", ps1_text)
            self.assertNotIn("/repos/wt-dirty", ps1_text)

    def test_render_prune_ps1_refuses_dirty_or_main_in_tampered_report(self) -> None:
        base_report = {
            "generated_at": "2026-12-24T00:00:00+00:00",
            "repo_root": "/repos/main",
            "base_ref": "main",
            "base_commit": "111111111111",
            "main_worktree": {"path": "/repos/main"},
            "summary": {
                "safe_to_prune": 1,
                "dirty_protected": 0,
                "unmerged_protected": 0,
                "keep_protected": 0,
            },
            "safe_to_prune": [
                {
                    "path": "/repos/main",
                    "is_main": False,
                    "is_dirty": False,
                    "classification": "safe_to_prune",
                }
            ],
        }
        with self.assertRaises(AssertionError):
            worktree_audit.render_prune_ps1(base_report)

        base_report["safe_to_prune"] = [
            {
                "path": "/repos/dirty-wt",
                "is_main": False,
                "is_dirty": True,
                "classification": "safe_to_prune",
            }
        ]
        with self.assertRaises(AssertionError):
            worktree_audit.render_prune_ps1(base_report)


@unittest.skipUnless(shutil.which("git"), "git binary is required for integration test")
class TestWorktreeAuditIntegration(unittest.TestCase):
    def _git(self, cwd: Path, *args: str) -> str:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(cwd),
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            self.fail(
                f"git {' '.join(args)} failed in {cwd} (rc={proc.returncode}):\n"
                f"stdout={proc.stdout}\nstderr={proc.stderr}"
            )
        return proc.stdout.strip()

    def test_end_to_end_temp_git_repo_and_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            main_repo = root / "z502-c103-main"
            main_repo.mkdir()

            self._git(main_repo, "init", "-b", "main")
            self._git(main_repo, "config", "user.name", "Test User")
            self._git(main_repo, "config", "user.email", "test@example.com")

            (main_repo / "README.md").write_text("base\n", encoding="utf-8")
            self._git(main_repo, "add", "README.md")
            self._git(main_repo, "commit", "-m", "initial commit")

            # 1. safe_to_prune (merged ancestor + untracked .local file)
            wt_merged = root / "z502-c103-wt-merged"
            self._git(main_repo, "worktree", "add", "-b", "feat-merged", str(wt_merged), "main")
            (wt_merged / "merged.txt").write_text("merged content\n", encoding="utf-8")
            self._git(wt_merged, "add", "merged.txt")
            self._git(wt_merged, "commit", "-m", "add merged.txt")
            self._git(main_repo, "merge", "--ff-only", "feat-merged")
            local_dir = wt_merged / ".local"
            local_dir.mkdir()
            (local_dir / "ignored_cache.bin").write_text("local only\n", encoding="utf-8")

            # 2. safe_to_prune (patch-equivalent via cherry-pick onto diverged main)
            wt_cherry = root / "z502-c103-wt-cherry"
            self._git(main_repo, "worktree", "add", "-b", "feat-cherry", str(wt_cherry), "main")
            (wt_cherry / "cherry.txt").write_text("cherry content\n", encoding="utf-8")
            self._git(wt_cherry, "add", "cherry.txt")
            self._git(wt_cherry, "commit", "-m", "add cherry.txt")
            cherry_sha = self._git(wt_cherry, "rev-parse", "HEAD")
            # Advance main so feat-cherry is NOT an ancestor of main
            (main_repo / "main_advance.txt").write_text("main moved\n", encoding="utf-8")
            self._git(main_repo, "add", "main_advance.txt")
            self._git(main_repo, "commit", "-m", "advance main before cherry-pick")
            self._git(main_repo, "cherry-pick", cherry_sha)

            # 3. dirty_protected (merged branch but modified tracked file)
            wt_dirty = root / "z502-c103-wt-dirty"
            self._git(main_repo, "worktree", "add", "-b", "feat-dirty", str(wt_dirty), "main")
            (wt_dirty / "README.md").write_text("uncommitted edit\n", encoding="utf-8")

            # 4. unmerged_protected (clean tree with unmerged commit)
            wt_unmerged = root / "z502-c103-wt-unmerged"
            self._git(main_repo, "worktree", "add", "-b", "feat-unmerged", str(wt_unmerged), "main")
            (wt_unmerged / "wip.txt").write_text("not merged yet\n", encoding="utf-8")
            self._git(wt_unmerged, "add", "wip.txt")
            self._git(wt_unmerged, "commit", "-m", "wip feature")

            # 5. keep_protected (clean & merged, protected by --keep-pattern)
            wt_keep = root / "z502-c103-wt-keep"
            self._git(main_repo, "worktree", "add", "-b", "feat-keep-me", str(wt_keep), "main")

            json_out = root / "out" / "audit.json"
            md_out = root / "out" / "audit.md"
            ps1_out = root / "out" / "prune.ps1"

            rc = worktree_audit.main(
                [
                    "--repo",
                    str(main_repo),
                    "--json-out",
                    str(json_out),
                    "--md-out",
                    str(md_out),
                    "--emit-ps1",
                    str(ps1_out),
                    "--keep-pattern",
                    "*keep*",
                ]
            )
            self.assertEqual(rc, 0)
            self.assertTrue(json_out.exists())
            self.assertTrue(md_out.exists())
            self.assertTrue(ps1_out.exists())

            report = json.loads(json_out.read_text(encoding="utf-8"))
            self.assertTrue(report["read_only"])
            self.assertEqual(report["summary"]["non_main_worktrees"], 5)
            self.assertEqual(report["summary"]["safe_to_prune"], 2)
            self.assertEqual(report["summary"]["dirty_protected"], 1)
            self.assertEqual(report["summary"]["unmerged_protected"], 1)
            self.assertEqual(report["summary"]["keep_protected"], 1)

            by_branch = {
                w["branch"]: w for w in report["worktrees"] if not w["is_main"]
            }
            self.assertEqual(by_branch["feat-merged"]["classification"], "safe_to_prune")
            self.assertEqual(by_branch["feat-merged"]["merge_status"], "merged_ancestor")
            self.assertEqual(by_branch["feat-cherry"]["classification"], "safe_to_prune")
            self.assertEqual(by_branch["feat-cherry"]["merge_status"], "patch_equivalent")
            self.assertEqual(by_branch["feat-dirty"]["classification"], "dirty_protected")
            self.assertEqual(by_branch["feat-unmerged"]["classification"], "unmerged_protected")
            self.assertEqual(by_branch["feat-keep-me"]["classification"], "keep_protected")

            md_text = md_out.read_text(encoding="utf-8")
            self.assertIn("`base`", md_text)
            self.assertIn("`non_main` | 5", md_text)
            self.assertIn("`safe_to_prune` | 2", md_text)
            self.assertIn("`dirty_protected` | 1", md_text)
            self.assertIn("`unmerged_protected` | 1", md_text)
            self.assertIn("`keep_protected` | 1", md_text)
            self.assertIn("WARNING (`dirty_protected`)", md_text)
            for group in (
                "dirty_protected",
                "unmerged_protected",
                "keep_protected",
                "safe_to_prune",
            ):
                self.assertIn(f"### `{group}`", md_text)
            for branch in (
                "feat-merged",
                "feat-cherry",
                "feat-dirty",
                "feat-unmerged",
                "feat-keep-me",
            ):
                self.assertIn(f"`{branch}`", md_text)
            self.assertIn("README.md", md_text)
            self.assertIn("1 commit(s) not merged into main", md_text)
            self.assertIn("matched --keep-pattern: *keep*", md_text)
            self.assertNotIn("git worktree remove", md_text)

            ps1_text = ps1_out.read_text(encoding="utf-8")
            self.assertIn("人工复核", ps1_text)
            self.assertIn("z502-c103-wt-merged", ps1_text)
            self.assertIn("z502-c103-wt-cherry", ps1_text)
            self.assertNotIn("z502-c103-wt-dirty", ps1_text)
            self.assertNotIn("z502-c103-wt-unmerged", ps1_text)
            self.assertNotIn("z502-c103-wt-keep", ps1_text)
            self.assertNotIn("z502-c103-main", ps1_text)

            # Verify strictly read-only: every worktree directory still exists.
            for wt in (main_repo, wt_merged, wt_cherry, wt_dirty, wt_unmerged, wt_keep):
                self.assertTrue(wt.exists(), f"Worktree should not have been deleted: {wt}")


if __name__ == "__main__":
    unittest.main()
