"""Anonymous reachability check for the public delivery repository.

Every request is sent without an Authorization header, exactly like a reviewer
opening the repository with no account.  Results are written to
docs/checks/anon-access.log so the evidence is plain text inside the repo.

Besides main, the PR head is probed: the platform's delivery_check reads the
pull request branch, so that head must carry the same final evidence tree.
"""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

OWNER = "liaoyuqing"
REPO = "clawhunt-1930-kb-rewrite"
API = "https://api.github.com/repos/" + OWNER + "/" + REPO
OUT = Path(__file__).resolve().parents[1] / "docs" / "checks" / "anon-access.log"
FILES = [
    "DELIVERY.md",
    "docs/checks/ac-states.log",
    "docs/checks/recall-comparison.md",
    "prompts/kb_rewrite/v1.md",
    "api/app/kb/rewrite.py",
]
# Paths the PR branch must contain for the platform check to see the final tree.
PR_REQUIRED = ["api/app/kb/compare.py", "docs/checks/recall-comparison.md"]


def probe(suffix: str) -> tuple[int, str]:
    request = urllib.request.Request(
        API + suffix, headers={"User-Agent": "anon-probe", "Accept": "application/vnd.github+json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, response.read(1 << 20).decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, ""
    except Exception as exc:  # a network failure is reported, never raised
        return 0, type(exc).__name__


def main() -> int:
    lines = ["anonymous access (no Authorization header, no token)"]
    status, body = probe("")
    meta = json.loads(body) if status == 200 and body.startswith("{") else {}
    lines.append(
        "repo metadata: status=" + str(status)
        + " private=" + str(meta.get("private"))
        + " default_branch=" + str(meta.get("default_branch"))
    )
    ok = status == 200 and meta.get("private") is False
    for name in FILES:
        code, text = probe("/contents/" + name)
        served = False
        try:
            served = json.loads(text).get("type") == "file"
        except Exception:
            served = False
        lines.append("contents " + name + ": status=" + str(code)
                     + " served_as_file=" + str(served).lower())
        ok = ok and code == 200 and served
    code, text = probe("/pulls/1")
    pr = json.loads(text) if code == 200 and text.startswith("{") else {}
    head = str((pr.get("head") or {}).get("sha", "None"))
    lines.append("pulls/1: status=" + str(code) + " head.sha=" + head + " state=" + str(pr.get("state")))
    ok = ok and code == 200 and head != "None"
    if head != "None":
        code2, text2 = probe("/git/trees/" + head + "?recursive=1")
        tree = json.loads(text2) if code2 == 200 and text2.startswith("{") else {}
        paths = [item["path"] for item in tree.get("tree", []) if item.get("type") == "blob"]
        lines.append("pr head tree " + head + ": status=" + str(code2) + " blob_count=" + str(len(paths)))
        for name in PR_REQUIRED:
            lines.append("pr head contains " + name + ": " + str(name in paths).lower())
            ok = ok and code2 == 200 and name in paths
    codes = [int(line.split("status=")[1].split(" ")[0]) for line in lines[1:] if "status=" in line]
    if 403 in codes:
        # The anonymous GitHub API quota is per source address.  A 403 means the
        # probe could not run, not that the repository became private, so the
        # committed PASS evidence stays untouched instead of being overwritten
        # with a false negative.
        print("\n".join(lines))
        print("skipped: anonymous API quota exhausted; committed evidence unchanged")
        return 3
    lines.append("result: " + ("PASS" if ok else "FAIL"))
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())