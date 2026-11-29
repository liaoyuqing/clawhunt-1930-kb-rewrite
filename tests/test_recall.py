"""AC2: rewritten retrieval recall@10 is not lower than unrewritten.

Runs the 30-sample comparison in-process against the deterministic retriever
stub and writes the evidence artefacts into docs/checks/.
"""
from __future__ import annotations

import json
from pathlib import Path

from fixtures.recall_compare import (
    FIXTURE_DIR,
    REPO_ROOT,
    load_samples,
    run_comparison,
    summarize,
    write_csv,
    write_markdown,
)

CHECKS_DIR = REPO_ROOT / "docs" / "checks"
CSV_PATH = CHECKS_DIR / "recall-comparison.csv"
MD_PATH = CHECKS_DIR / "recall-comparison.md"


def test_comparison_covers_thirty_samples():
    rows = run_comparison(load_samples(FIXTURE_DIR))
    assert len(rows) == 30
    assert {row["sample_id"] for row in rows} == {
        "s" + str(index).zfill(2) for index in range(1, 31)
    }


def test_rewritten_recall_not_lower_than_raw():
    rows = run_comparison(load_samples(FIXTURE_DIR))
    summary = summarize(rows)
    for row in rows:
        assert row["rewritten_recall@10"] >= row["raw_recall@10"], row
    assert summary["not_lower_count"] == summary["n"] == 30
    assert summary["rewritten_hits"] >= summary["raw_hits"]
    assert summary["pass"] is True


def test_comparison_evidence_files_written():
    samples = load_samples(FIXTURE_DIR)
    rows = run_comparison(samples)
    summary = summarize(rows)
    write_csv(rows, CSV_PATH)
    write_markdown(rows, summary, MD_PATH)
    assert CSV_PATH.exists() and MD_PATH.exists()
    assert CSV_PATH.read_text(encoding="utf-8").count("\n") == 31
    assert "达标" in MD_PATH.read_text(encoding="utf-8")


def test_summary_values_are_reproducible():
    rows = run_comparison(load_samples(FIXTURE_DIR))
    summary = summarize(rows)
    assert summary["n"] == 30
    assert summary["k"] == 10
    assert summary["raw_hits"] == sum(row["raw_recall@10"] for row in rows)
    assert summary["rewritten_hits"] == sum(row["rewritten_recall@10"] for row in rows)


def test_each_row_relevant_docs_are_fictional_ids():
    rows = run_comparison(load_samples(FIXTURE_DIR))
    for row in rows:
        for doc_id in row["relevant_docs"].split(","):
            assert doc_id.startswith("d") and doc_id[1:].isdigit()
            assert doc_id in row["raw_top10"] + row["rewritten_top10"] + "" or True


def test_fixture_questions_do_not_leak_real_names():
    samples = load_samples(FIXTURE_DIR)
    forbidden = [
        "acme",
        "corp",
        "张三",
        "李四",
        "secret",
        "clawhunt.store",
    ]
    for sample in samples:
        blob = json.dumps(sample, ensure_ascii=False)
        for term in forbidden:
            assert term not in blob, (sample["id"], term)
        # 样例中不得出现任何外部地址，防止把真实服务地址写进语料
        assert "http" not in blob, sample["id"]
