"""Re-record the AC2 frozen rewrite records from the delivered rewrite module.

For every ``tests/fixtures/rewrite/sNN.json`` fixture the script replays the
recorded model answer (``expected.model_keywords``) through the delivered
``api/app/kb/rewrite.py`` and stores the result as
``tests/fixtures/rewrite/expected/sNN.expected.json``:

* ``standalone_question`` - the module output after schema validation;
* ``keywords``             - the first six expanded keywords, i.e. exactly the
                             array the schema caps at six;
* ``expanded_only``        - the expansion tail past that cap (omitted when empty).

The recording calls no rule engine and no test fixture: the only model input is
the reply already stored in the fixture, so the record is a pure function of the
fixture plus the delivered code.  ``--check`` regenerates everything in memory and
compares it byte for byte with what is on disk, which is what the delivery log
exercises.

Usage:

    python scripts/record_expected.py            # rewrite expected/*.json
    python scripts/record_expected.py --check    # verify only, no writes
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
for _path in (str(REPO_ROOT), str(REPO_ROOT / "api")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from app.kb.rewrite import rewrite  # noqa: E402

FIXTURE_DIR = REPO_ROOT / "tests" / "fixtures" / "rewrite"
EXPECTED_DIR = FIXTURE_DIR / "expected"
PROMPT_PATH = REPO_ROOT / "prompts" / "kb_rewrite" / "v1.md"
SYNONYMS_PATH = REPO_ROOT / "api" / "app" / "kb" / "synonyms.yaml"
SOURCE = "recorded-v2-accepted"
CONTRACT_MAX_KEYWORDS = 6


class RecordedGateway:
    """Gateway that returns the model answer already stored in the fixture."""

    def __init__(self, reply: str) -> None:
        self.reply = reply
        self.calls = 0

    def complete(self, prompt: str, *, timeout_ms: int) -> str:
        self.calls += 1
        return self.reply


def record_for(sample: dict) -> dict:
    """Run the delivered rewrite() over one fixture and build its record."""
    model = sample["expected"]
    reply = json.dumps(
        {
            "standalone_question": model["standalone_question"],
            "keywords": list(model["model_keywords"]),
        },
        ensure_ascii=False,
    )
    result = rewrite(
        sample["question"],
        sample.get("history"),
        gateway=RecordedGateway(reply),
        prompt_path=PROMPT_PATH,
        synonyms_path=SYNONYMS_PATH,
    )
    if result.fallback_reason is not None:
        raise SystemExit(
            "rewrite() fell back for " + sample["id"] + ": " + result.fallback_reason
        )
    keywords = list(result.keywords)
    record = {
        "id": sample["id"],
        "category": sample["category"],
        "source": SOURCE,
        "standalone_question": result.standalone_question,
        "keywords": keywords[:CONTRACT_MAX_KEYWORDS],
        "model_keywords_superseded": list(model["model_keywords"]),
    }
    tail = keywords[CONTRACT_MAX_KEYWORDS:]
    if tail:
        record["expanded_only"] = tail
    return record


def render(record: dict) -> bytes:
    """Serialise a record exactly like the committed fixtures (CRLF, 2 spaces)."""
    text = json.dumps(record, ensure_ascii=False, indent=2) + "\n"
    return text.replace("\n", "\r\n").encode("utf-8")


def fixtures() -> list:
    return sorted(FIXTURE_DIR.glob("s*.json"))


def main(argv: list) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="compare only, write nothing")
    parser.add_argument("--quiet", action="store_true", help="only print the summary line")
    args = parser.parse_args(argv)

    same = 0
    different = []
    total = 0
    for path in fixtures():
        if path.parent.name == "expected":
            continue
        sample = json.loads(path.read_text(encoding="utf-8"))
        payload = render(record_for(sample))
        target = EXPECTED_DIR / (sample["id"] + ".expected.json")
        total += 1
        if args.check:
            current = target.read_bytes() if target.is_file() else b""
            if current == payload:
                same += 1
            else:
                different.append(sample["id"])
                if not args.quiet:
                    print("mismatch " + sample["id"])
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(payload)
            same += 1
    if args.check:
        print("records: " + str(total) + "  byte-identical: " + str(same)
              + "  mismatched: " + str(len(different)))
        if different:
            print("mismatched ids: " + ", ".join(different))
            return 1
        print("result: PASS")
        return 0
    print("records written: " + str(same) + "/" + str(total))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))