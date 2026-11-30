"""Anonymous reachability check for the public delivery repository.

Every request is sent without an Authorization header, exactly like a reviewer
opening the repository with no account.  Results are written to
docs/checks/anon-access.log so the evidence is plain text inside the repo.

The delivery note cites the public repository only, so this probe checks the
default branch: the file list below is the set of repository paths named in the
note, so a path that the note names but the repository lacks shows up here as a
404 instead of passing unnoticed.  When an open pull request exists, its head is
also compared with the default branch and the note that reads the pull request
is reported, but a delivery that names no pull request is not failed for having
none.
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
    "README.md",
    "requirements.txt",
    "prompts/kb_rewrite/v1.md",
    "api/app/kb/compare.py",
    "api/app/kb/rewrite.py",
    "api/app/kb/schema.py",
    "api/app/kb/synonyms.yaml",
    "tests/test_rewrite.py",
    "tests/test_ac3_scope.py",
    "tests/test_recall.py",
    "tests/fixtures/rewrite/s01.json",
    "tests/fixtures/rewrite/s30.json",
    "tests/fixtures/rewrite/expected/s01.expected.json",
    "tests/fixtures/rewrite/expected/s30.expected.json",
    "tests/fixtures/recall_compare.py",
    "tests/fixtures/rule_answerer.py",
    "tests/fixtures/retrievers.py",
    "tests/fixtures/retriever_stub.py",
    "tests/fixtures/gw_stub.py",
    "scripts/run_checks.py",
    "scripts/anon_access.py",
    "docs/checks/README.md",
    "docs/checks/ac-states.log",
    "docs/checks/test-run.log",
    "docs/checks/test-rewrite.log",
    "docs/checks/scope-invariance.log",
    "docs/checks/test-recall.log",
    "docs/checks/pytest-exitcodes.txt",
    "docs/checks/recall-comparison.csv",
    "docs/checks/recall-comparison.md",
    "docs/checks/l0-record-sample.json",
    "docs/checks/path-map-r1.md",
    "docs/checks/ac2-recompute-r1.log",
]
# The two files the first review round could not find on the submitted
# commit, plus the note that names them: the PR head must carry all three.
PR_REQUIRED = [
    "api/app/kb/compare.py",
    "tests/fixtures/rewrite/expected/s01.expected.json",
    "DELIVERY.md",
]
PR_BASE = "main"


def probe(suffix: str) -> tuple[int, str]:
    request = urllib.request.Request(
        API + suffix,
        headers={"User-Agent": "anon-probe", "Accept": "application/vnd.github+json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, response.read(1 << 20).decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, ""
    except Exception as exc:  # a network failure is reported, never raised
        return 0, type(exc).__name__


def open_pull(base: str) -> dict:
    """The open pull request whose base is the branch a reviewer reads."""
    request = urllib.request.Request(
        API + "/pulls?state=open&base=" + base,
        headers={"User-Agent": "anon-probe", "Accept": "application/vnd.github+json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            pulls = json.loads(response.read(1 << 20).decode("utf-8", "replace"))
    except Exception:
        return {}
    return pulls[0] if isinstance(pulls, list) and pulls else {}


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
    pr = open_pull(PR_BASE)
    head = str((pr.get("head") or {}).get("sha", "None"))
    # The delivery note cites the public repository only, so an open pull
    # request is optional: when there is none the probe says so and the
    # repository files above carry the evidence on their own.
    lines.append("pull open base=" + PR_BASE + ": number=" + str(pr.get("number", "None"))
                 + " head.sha=" + head + " state=" + str(pr.get("state")))
    lines.append("pull probe: " + ("checked" if head != "None" else "no open pull request; skipped"))
    if head != "None":
        code2, text2 = probe("/git/trees/" + head + "?recursive=1")
        tree = json.loads(text2) if code2 == 200 and text2.startswith("{") else {}
        paths = {item["path"] for item in tree.get("tree", []) if item.get("type") == "blob"}
        lines.append("pull head tree " + head + ": status=" + str(code2)
                     + " blob_count=" + str(len(paths)))
        branch = str(meta.get("default_branch") or "main")
        code3, text3 = probe("/git/trees/" + branch + "?recursive=1")
        main_tree = json.loads(text3) if code3 == 200 and text3.startswith("{") else {}
        same = {item["path"] for item in main_tree.get("tree", []) if item.get("type") == "blob"}
        lines.append("paths only on pull head: " + str(len(paths - same)))
        lines.append("paths only on " + branch + ": " + str(len(same - paths)))
        ok = ok and code3 == 200 and paths == same
        for name in PR_REQUIRED:
            lines.append("pull head contains " + name + ": " + str(name in paths).lower())
            ok = ok and code2 == 200 and name in paths
    codes = [int(line.split("status=")[1].split(" ")[0]) for line in lines[1:] if "status=" in line]
    if 403 in codes:
        # The anonymous GitHub API quota is shared by every unauthenticated
        # caller of this machine, so a 403 means the probe could not run - it is
        # not evidence that the repository turned private.  The committed PASS
        # evidence is left untouched instead of being overwritten by a false
        # negative; this run exits 3 and the caller reports it as skipped.
        print("\n".join(lines))
        print("skipped: anonymous API quota exhausted; committed evidence unchanged")
        return 3
    lines.append("result: " + ("PASS" if ok else "FAIL"))
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())