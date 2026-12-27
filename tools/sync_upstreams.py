#!/usr/bin/env python3
"""Track and optionally fast-forward upstream GitHub reference repositories."""

from __future__ import annotations

import argparse
import json
import subprocess
import urllib.request
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_UPSTREAMS = REPO_ROOT / "config" / "upstreams.json"


def _git(path: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(path), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def fetch_github_head(repo_slug: str, branch: str, timeout: int = 15) -> dict[str, str]:
    url = f"https://api.github.com/repos/{repo_slug}/commits/{branch}"
    req = urllib.request.Request(url, headers={"User-Agent": "z502-c103-qemu-sync"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    msg = payload["commit"]["message"].splitlines()[0]
    date = payload["commit"]["committer"]["date"][:10]
    return {"sha": payload["sha"][:7], "date": date, "subject": msg}


def check_local_repo(
    entry: dict[str, Any], repo_root: Path = REPO_ROOT, do_fetch: bool = False, do_pull: bool = False
) -> dict[str, Any]:
    rel = entry.get("local_path")
    out: dict[str, Any] = {
        "id": entry["id"],
        "github": entry["github"],
        "recorded_sha": entry["recorded_sha"],
        "recorded_date": entry["recorded_date"],
        "local_status": "not_cloned",
        "local_sha": None,
        "behind": None,
        "ahead": None,
        "dirty_tracked": 0,
        "pulled": False,
        "note": "",
    }
    if not rel:
        return out
    p = (repo_root / rel).resolve()
    if not p.exists():
        out["local_status"] = "missing"
        return out
    if not (p / ".git").exists():
        out["local_status"] = "snapshot_non_git"
        return out

    out["local_status"] = "git_ok"
    head = _git(p, "rev-parse", "--short=7", "HEAD")
    if head.returncode == 0:
        out["local_sha"] = head.stdout.strip()

    st = _git(p, "status", "--porcelain")
    if st.returncode == 0:
        tracked_dirty = [ln for ln in st.stdout.splitlines() if ln.strip() and not ln.startswith("??")]
        out["dirty_tracked"] = len(tracked_dirty)

    if do_fetch or do_pull:
        f = _git(p, "fetch", "--all", "--prune")
        if f.returncode != 0:
            out["note"] = f"fetch failed: {f.stderr.strip()}"
            return out

    upstream_ref = f"origin/{entry['branch']}"
    behind = _git(p, "rev-list", "--count", f"HEAD..{upstream_ref}")
    ahead = _git(p, "rev-list", "--count", f"{upstream_ref}..HEAD")
    if behind.returncode == 0:
        out["behind"] = int(behind.stdout.strip())
    if ahead.returncode == 0:
        out["ahead"] = int(ahead.stdout.strip())

    if do_pull and out["behind"] and out["behind"] > 0:
        if out["dirty_tracked"] > 0:
            out["note"] = "skipped pull: tracked local modifications present"
        else:
            pl = _git(p, "pull", "--ff-only")
            if pl.returncode == 0:
                out["pulled"] = True
                out["local_sha"] = _git(p, "rev-parse", "--short=7", "HEAD").stdout.strip()
                out["behind"] = 0
                out["note"] = "fast-forwarded cleanly"
            else:
                out["note"] = f"pull --ff-only failed: {pl.stderr.strip()}"

    return out


def run_check(
    upstreams_path: Path = DEFAULT_UPSTREAMS,
    repo_root: Path = REPO_ROOT,
    do_fetch: bool = False,
    do_pull: bool = False,
    online: bool = False,
) -> list[dict[str, Any]]:
    cfg = json.loads(upstreams_path.read_text(encoding="utf-8"))
    results = []
    for entry in cfg["repos"]:
        item = check_local_repo(entry, repo_root=repo_root, do_fetch=do_fetch, do_pull=do_pull)
        if online:
            try:
                gh = fetch_github_head(entry["github"], entry["branch"])
                item["github_head"] = gh
                item["has_upstream_update"] = gh["sha"] != entry["recorded_sha"][:7]
            except Exception as exc:  # noqa: BLE001
                item["github_error"] = str(exc)
        results.append(item)
    return results


def print_table(rows: list[dict[str, Any]]) -> None:
    print("=== Upstream Reference Repo Status ===")
    for r in rows:
        local = r["local_sha"] or r["local_status"]
        rec = f"{r['recorded_sha']} ({r['recorded_date']})"
        sync = ""
        if r["behind"] is not None:
            sync = f" | behind={r['behind']} ahead={r['ahead']}"
        gh_txt = ""
        if "github_head" in r:
            gh = r["github_head"]
            tag = "NEW!" if r.get("has_upstream_update") else "SYNC"
            gh_txt = f" | GH[{tag}]={gh['sha']} ({gh['date']}) {gh['subject'][:48]}"
        elif "github_error" in r:
            gh_txt = f" | GH_ERR={r['github_error']}"
        note = f" | {r['note']}" if r["note"] else ""
        print(f"  {r['id']:22s} rec={rec:20s} local={local:16s}{sync}{gh_txt}{note}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check/sync upstream EXPEED 7 QEMU reference repos.")
    parser.add_argument("--config", type=Path, default=DEFAULT_UPSTREAMS, help="Path to upstreams.json")
    parser.add_argument("--fetch", action="store_true", help="Run git fetch on local reference repos")
    parser.add_argument("--pull", action="store_true", help="Fast-forward clean local reference repos")
    parser.add_argument("--online", action="store_true", help="Query GitHub API for latest remote HEAD")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")
    args = parser.parse_args(argv)

    rows = run_check(
        upstreams_path=args.config,
        do_fetch=args.fetch,
        do_pull=args.pull,
        online=args.online,
    )
    if args.as_json:
        print(json.dumps(rows, indent=2, ensure_ascii=False))
    else:
        print_table(rows)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
