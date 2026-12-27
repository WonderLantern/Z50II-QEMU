#!/usr/bin/env python3
"""Quick GitHub search helper for EXPEED 7 / Nikon QEMU & upstream QEMU troubleshooting."""

from __future__ import annotations

import argparse
import json
import sys
import urllib.parse
import urllib.request
from typing import Any

EXPEED7_REPOS = [
    "WonderLantern/zf-qemu",
    "WonderLantern/z63-qemu",
    "WonderLantern/zr-qemu",
    "WonderLantern/z9-qemu",
    "RdWing/z8-qemu",
    "YCX81/z8-qemu",
    "Anasshlaibi/nikon-zr-opengate-lab",
]


def build_query(keyword: str, scope: str) -> str:
    if scope == "expeed7":
        repo_filter = " ".join(f"repo:{r}" for r in EXPEED7_REPOS)
        return f"{keyword} {repo_filter}"
    if scope == "qemu":
        return f"{keyword} repo:qemu/qemu"
    return keyword


def search_github(
    keyword: str,
    kind: str = "commits",
    scope: str = "expeed7",
    limit: int = 8,
    timeout: int = 15,
) -> list[dict[str, Any]]:
    if kind not in ("commits", "issues", "repositories"):
        raise ValueError(f"Unsupported kind: {kind}")
    q = build_query(keyword, scope)
    params = urllib.parse.urlencode({"q": q, "per_page": str(limit)})
    url = f"https://api.github.com/search/{kind}?{params}"
    headers = {
        "User-Agent": "z502-c103-qemu-search",
        "Accept": "application/vnd.github+json",
    }
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    items: list[dict[str, Any]] = []
    for raw in data.get("items", [])[:limit]:
        if kind == "commits":
            msg = raw["commit"]["message"].splitlines()[0]
            date = raw["commit"]["committer"]["date"][:10]
            repo = raw["repository"]["full_name"]
            items.append(
                {
                    "repo": repo,
                    "sha": raw["sha"][:7],
                    "date": date,
                    "title": msg,
                    "url": raw["html_url"],
                }
            )
        elif kind == "issues":
            items.append(
                {
                    "repo": raw["repository_url"].split("/repos/")[-1],
                    "number": raw["number"],
                    "state": raw["state"],
                    "title": raw["title"],
                    "url": raw["html_url"],
                }
            )
        else:
            items.append(
                {
                    "repo": raw["full_name"],
                    "stars": raw["stargazers_count"],
                    "pushed": (raw.get("pushed_at") or "")[:10],
                    "title": raw.get("description") or "",
                    "url": raw["html_url"],
                }
            )
    return items


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Search GitHub commits/issues/repos for QEMU blockers.")
    parser.add_argument("keyword", help="Search query keywords")
    parser.add_argument("--kind", choices=("commits", "issues", "repositories"), default="commits")
    parser.add_argument("--scope", choices=("expeed7", "qemu", "all"), default="expeed7")
    parser.add_argument("--limit", type=int, default=8)
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args(argv)

    try:
        items = search_github(args.keyword, kind=args.kind, scope=args.scope, limit=args.limit)
    except Exception as exc:  # noqa: BLE001
        print(f"GitHub search failed: {exc}", file=sys.stderr)
        return 1

    if args.as_json:
        print(json.dumps(items, indent=2, ensure_ascii=False))
        return 0

    print(f"=== GitHub Search ({args.kind} / scope={args.scope}): {args.keyword!r} ===")
    if not items:
        print("  (no matches)")
        return 0
    for it in items:
        if args.kind == "commits":
            print(f"  [{it['repo']}] {it['sha']} ({it['date']}) {it['title']}")
        elif args.kind == "issues":
            print(f"  [{it['repo']}#{it['number']} {it['state']}] {it['title']}")
        else:
            print(f"  [{it['repo']} ★{it['stars']} {it['pushed']}] {it['title']}")
        print(f"      {it['url']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
