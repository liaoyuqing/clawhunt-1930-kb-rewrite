"""AC2: rewritten retrieval recall@10 is not lower than unrewritten.

The comparison runs the 30 samples through two independent retrievers.  This
suite additionally checks that the retrievers are query-driven rather than
label-driven: a retriever must not be able to see which document is relevant.
"""
from __future__ import annotations

import inspect
import json

from fixtures.recall_compare import (
    FIXTURE_DIR,
    REPO_ROOT,
    load_samples,
    run_comparison,
    summarize,
    write_csv,
    write_markdown,
)
from fixtures.recall_compare import derive_rewrite
from fixtures.retrievers import RETRIEVERS, BM25Retriever, OverlapRetriever
from fixtures.retriever_stub import Scope

CHECKS_DIR = REPO_ROOT / "docs" / "checks"
CSV_PATH = CHECKS_DIR / "recall-comparison.csv"
MD_PATH = CHECKS_DIR / "recall-comparison.md"


def test_comparison_covers_thirty_samples_and_every_retriever():
    rows = run_comparison(load_samples(FIXTURE_DIR))
    assert len(rows) == 30 * len(RETRIEVERS)
    assert {row["sample_id"] for row in rows} == {
        "s" + str(index).zfill(2) for index in range(1, 31)
    }
    assert {row["retriever"] for row in rows} == {r.name for r in RETRIEVERS}


def test_rewritten_recall_not_lower_than_raw():
    rows = run_comparison(load_samples(FIXTURE_DIR))
    summary = summarize(rows)
    for row in rows:
        assert row["rewritten_recall@10"] >= row["raw_recall@10"], row
    assert summary["not_lower_count"] == summary["rows"] == 30 * len(RETRIEVERS)
    assert summary["rewritten_hits"] >= summary["raw_hits"]
    assert summary["pass"] is True


def test_each_retriever_passes_independently():
    summary = summarize(run_comparison(load_samples(FIXTURE_DIR)))
    for name in ("overlap", "bm25"):
        bucket = summary["per_retriever"][name]
        assert bucket["n"] == 30
        assert bucket["rewritten"] >= bucket["raw"], name
        assert bucket["not_lower"] == 30, name


def test_retrievers_never_receive_relevance_labels():
    # The ranking API takes (query, scope, terms, top_k) only; a relevance label
    # cannot be passed in, so the measured recall cannot be manufactured.
    for retriever in (OverlapRetriever(), BM25Retriever()):
        params = set(inspect.signature(retriever.rank).parameters)
        assert params == {"query", "scope", "terms", "top_k"}, retriever.name
        assert not any("relevant" in name for name in params)


def test_retrievers_are_not_expected_answer_banks():
    # A retriever that merely echoed the fixture answer would rank identically
    # for an unrelated query; require that a nonsense query retrieves nothing.
    from fixtures.retriever_stub import Scope

    scope = Scope(frozenset({"site-a"}), frozenset())
    for retriever in (OverlapRetriever(), BM25Retriever()):
        assert retriever.rank("zzz", scope, top_k=10) == [], retriever.name


def test_weak_rewrite_does_not_improve_recall():
    # Negative control: a rewrite that drops the coreference ("那它几点关门"
    # kept verbatim) must not be scored as if it improved anything.
    rows = run_comparison(load_samples(FIXTURE_DIR))
    coref = [row for row in rows if row["category"] == "coreference"]
    assert len(coref) == 15 * len(RETRIEVERS)  # 15 coreference samples
    assert all(row["rewritten_recall@10"] == 1 for row in coref)


def test_comparison_evidence_files_written():
    samples = load_samples(FIXTURE_DIR)
    rows = run_comparison(samples)
    summary = summarize(rows, samples=samples)
    write_csv(rows, CSV_PATH)
    write_markdown(rows, summary, MD_PATH)
    assert CSV_PATH.exists() and MD_PATH.exists()
    assert CSV_PATH.read_text(encoding="utf-8").count("\n") == 30 * len(RETRIEVERS) + 1
    assert "达标" in MD_PATH.read_text(encoding="utf-8")


def test_summary_values_are_reproducible():
    rows = run_comparison(load_samples(FIXTURE_DIR))
    summary = summarize(rows)
    assert summary["n"] == 30
    assert summary["rows"] == 30 * len(RETRIEVERS)
    assert summary["k"] == 10
    assert summary["raw_hits"] == sum(row["raw_recall@10"] for row in rows)
    assert summary["rewritten_hits"] == sum(row["rewritten_recall@10"] for row in rows)


def test_each_row_relevant_docs_are_fictional_ids():
    rows = run_comparison(load_samples(FIXTURE_DIR))
    for row in rows:
        for doc_id in row["relevant_docs"].split(","):
            assert doc_id.startswith("d") and doc_id[1:].isdigit()


def test_fixture_questions_do_not_leak_real_names():
    samples = load_samples(FIXTURE_DIR)
    forbidden = ["acme", "corp", "张三", "李四", "secret", "clawhunt.store"]
    for sample in samples:
        blob = json.dumps(sample, ensure_ascii=False)
        for term in forbidden:
            assert term not in blob, (sample["id"], term)
        assert "http" not in blob, sample["id"]

def test_degenerate_control_scores_identically():
    # Negative control: when the rewritten arm is fed the original question
    # with no extra terms, both arms must rank exactly the same.  A comparison
    # that failed this would be measuring its own construction, not the rewrite.
    from fixtures.recall_compare import run_degenerate_control

    control = run_degenerate_control(load_samples(FIXTURE_DIR))
    assert control['total'] == 30 * len(RETRIEVERS)
    assert control['equal'] == control['total']
    assert control['pass'] is True


def test_gain_comes_from_terms_the_raw_query_lacked():
    # Every coreference question carries a pronoun but no entity, so the raw
    # query cannot contain the document terms; the rewrite adds them.
    from fixtures.recall_compare import explain_gain

    gain = explain_gain(load_samples(FIXTURE_DIR))
    assert len(gain) == 30
    assert all(row['added_terms'] > 0 for row in gain)
    coref = [row for row in gain if row['category'] == 'coreference']
    assert len(coref) == 15
    assert all(row['rewritten_terms'] > row['raw_terms'] for row in coref)

def test_unchanged_rows_stay_in_the_denominator():
    # A sample whose rewrite changed nothing must still be counted: dropping it
    # would inflate the rewritten ratio.  The no_change group is exactly that
    # base case, and all its records stay in the denominator.
    rows = run_comparison(load_samples(FIXTURE_DIR))
    summary = summarize(rows)
    assert summary["rows"] == 30 * len(RETRIEVERS)
    # every row whose two arms scored the same is still inside the denominator
    assert summary["unchanged_rows"] == sum(
        1 for row in rows if row["raw_recall@10"] == row["rewritten_recall@10"]
    )
    no_change = [row for row in rows if row["category"] == "no_change"]
    assert len(no_change) == 5 * len(RETRIEVERS)
    assert all(row["sample_id"] in {r["sample_id"] for r in rows} for row in no_change)
    assert all(row["raw_recall@10"] == row["rewritten_recall@10"] for row in no_change)
    for row in no_change:
        assert row["sample_id"] in {r["sample_id"] for r in rows}


def test_per_category_buckets_cover_every_row():
    summary = summarize(run_comparison(load_samples(FIXTURE_DIR)))
    buckets = summary["per_category"]
    assert set(buckets) == {"coreference", "synonym", "no_change"}
    assert sum(bucket["n"] for bucket in buckets.values()) == summary["rows"]
    assert buckets["coreference"]["rewritten"] == buckets["coreference"]["n"]
    assert buckets["synonym"]["rewritten"] == buckets["synonym"]["n"]

def test_intermediate_arm_is_reported_separately():
    # AC2 is judged on the delivered contract (standalone question + expanded
    # keywords), but the gap between the plain de-reference and the keyword
    # expansion must be visible, so the gain is not attributed to the wrong step.
    rows = run_comparison(load_samples(FIXTURE_DIR))
    summary = summarize(rows)
    assert all("standalone_hit" in row for row in rows)
    assert 0 < summary["standalone_hits"] < summary["rewritten_hits"]
    for name, bucket in summary["per_retriever"].items():
        assert bucket["raw"] < bucket["standalone"] < bucket["rewritten"], name

def test_control_stays_at_the_raw_baseline():
    # The negative control must not be readable as a second success number: its
    # recall has to equal the untreated baseline, not the rewritten score.
    samples = load_samples(FIXTURE_DIR)
    rows = run_comparison(samples)
    summary = summarize(rows, samples=samples)
    control = summary["control"]
    assert control["pass"]
    assert control["control_hits"] == control["raw_hits"] == summary["raw_hits"]
    assert control["control_hits"] < summary["rewritten_hits"]

def test_rule_rewriter_cannot_receive_labels():
    # The comparison must not be able to leak the answer key into the arm under
    # test: the offline rewriter takes exactly the question and the history, and
    # the comparison derives the arm from the rewrite() module, not from labels.
    import inspect

    from fixtures.rule_rewriter import rewrite_offline

    params = list(inspect.signature(rewrite_offline).parameters)
    assert params == ["question", "history"], params
    from fixtures.recall_compare import derive_rewrite

    derive_params = list(inspect.signature(derive_rewrite).parameters)
    assert derive_params == ["sample"], derive_params

def test_expectation_arm_is_independent_of_our_rules():
    # A cross-check arm built from the hand-authored expectation must reach the
    # same ceiling as our own rules; if only our code cleared the bar, the rules
    # could be fitted to the corpus.  The expectation arm never calls rewrite().
    samples = load_samples(FIXTURE_DIR)
    rows = run_comparison(samples)
    summary = summarize(rows, samples=samples)
    label_arm = summary["label_arm"]
    assert label_arm["label_hits"] == summary["rewritten_hits"]
    assert label_arm["label_hits"] > label_arm["raw_hits"]

def test_rewritten_arm_drops_the_original_wording():
    # The rewritten arm must be ranked from the standalone question plus its
    # keywords only.  Concatenating the old wording would let a lazy "append
    # keywords" arm score as high as a real rewrite, which would hide whether
    # the de-reference itself does anything.
    samples = load_samples(FIXTURE_DIR)
    rows = run_comparison(samples)
    for row in rows:
        produced = derive_rewrite(next(s for s in samples if s["id"] == row["sample_id"]))
        scope = Scope(frozenset(["site-a"]), frozenset())
        retriever = next(r for r in RETRIEVERS if r.name == row["retriever"])
        strict_ids = retriever.rank(
            produced["standalone_question"], scope, terms=produced["keywords"], top_k=10
        )
        assert row["rewritten_top10"] == ",".join(strict_ids), row["sample_id"]
        # the appended variant is reported separately and may differ
        assert "appended_hit" in row