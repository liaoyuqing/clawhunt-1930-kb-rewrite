"""Recall@k comparison: does the rewritten query retrieve at least as well?

This module is the AC2 deliverable.  It is not a test helper: it takes a corpus,
a list of samples and the retriever implementations as arguments, so the same
code can be pointed at a real index and at the fictional fixture corpus.

Design notes that decide whether the comparison proves anything:

  * The rewritten arm is produced by the real `rewrite()` through whatever
    gateway the caller injects.  The samples' expected outputs are never read,
    so the arm cannot be built from the labels it is scored against.
  * The retrievers only ever see corpus text and the query.  They are told
    nothing about which documents are relevant.
  * `held_out_halves()` splits the samples into two disjoint halves and requires
    "not lower" on each half separately.  A rewrite that merely rides one lucky
    query fails it.

Usage (see scripts/run_checks.py):

    report = compare(samples, corpus=CORPUS, retrievers=RETRIEVERS,
                     relevant_of=lambda s: s["relevant_docs"],
                     scope_of=lambda s: Scope(frozenset(s["scope"]["site_ids"]), frozenset()),
                     rewrite_of=lambda s: derive_rewrite(s, gateway), top_k=10)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, Iterable, List, Sequence

DEFAULT_TOP_K = 10


def recall_at_k(relevant: Iterable[str], ranked: Sequence[str], k: int) -> int:
    """1 when any relevant document is in the top-k, else 0."""
    relevant = set(relevant)
    if not relevant:
        return 0
    return 1 if relevant & set(list(ranked)[:k]) else 0


@dataclass
class Arm:
    """One side of the comparison over one retriever."""

    name: str
    hits: int = 0
    n: int = 0
    not_lower: int = 0

    def add(self, hit: int, below: bool) -> None:
        self.hits += int(hit)
        self.n += 1
        if hit and not below:
            self.not_lower += 1

    @property
    def recall(self) -> float:
        return self.hits / self.n if self.n else 0.0


@dataclass
class SampleRow:
    sample_id: str
    category: str
    retriever: str
    question: str
    standalone_question: str
    keywords: List[str]
    raw_top: List[str]
    rewritten_top: List[str]
    raw_hit: int
    rewritten_hit: int

    @property
    def not_lower(self) -> bool:
        return self.rewritten_hit >= self.raw_hit


@dataclass
class Report:
    top_k: int
    rows: List[SampleRow] = field(default_factory=list)
    per_retriever: Dict[str, Dict[str, float]] = field(default_factory=dict)
    per_half: List[Dict[str, object]] = field(default_factory=list)
    fallbacks: List[str] = field(default_factory=list)

    @property
    def raw_hits(self) -> int:
        return sum(row.raw_hit for row in self.rows)

    @property
    def rewritten_hits(self) -> int:
        return sum(row.rewritten_hit for row in self.rows)

    @property
    def not_lower(self) -> int:
        return sum(1 for row in self.rows if row.not_lower)

    @property
    def passed(self) -> bool:
        """AC2: every row not lower, and both held-out halves not lower."""
        if not self.rows:
            return False
        if self.not_lower != len(self.rows):
            return False
        return all(bool(half["passed"]) for half in self.per_half)


def held_out_halves(samples: Sequence[Dict]) -> List[Sequence[Dict]]:
    """Two disjoint halves: even and odd index, so neither can leak into the other."""
    return [samples[0::2], samples[1::2]]


def compare(
    samples: Sequence[Dict],
    *,
    retrievers: Sequence[object],
    relevant_of: Callable[[Dict], Sequence[str]],
    scope_of: Callable[[Dict], object],
    rewrite_of: Callable[[Dict], Dict],
    top_k: int = DEFAULT_TOP_K,
) -> Report:
    """Score raw question vs rewritten query per retriever.

    `rewrite_of` must return {"standalone_question", "keywords", "expanded",
    "fallback_reason"} where "expanded" is the keyword list after synonym
    expansion: that expansion is deployment configuration, so the caller - not
    this module - decides it.
    """
    report = Report(top_k=top_k)
    for sample in samples:
        scope = scope_of(sample)
        relevant = relevant_of(sample)
        produced = rewrite_of(sample)
        report.fallbacks.append(str(produced.get("fallback_reason")))
        terms = list(produced.get("expanded") or ())
        for retriever in retrievers:
            raw_top = list(retriever.rank(sample["question"], scope, terms=(), top_k=top_k))
            rewritten_top = list(
                retriever.rank(produced["standalone_question"], scope, terms=terms, top_k=top_k)
            )
            report.rows.append(
                SampleRow(
                    sample_id=str(sample["id"]),
                    category=str(sample.get("category", "")),
                    retriever=str(getattr(retriever, "name", type(retriever).__name__)),
                    question=str(sample["question"]),
                    standalone_question=str(produced["standalone_question"]),
                    keywords=list(produced.get("keywords") or []),
                    raw_top=raw_top,
                    rewritten_top=rewritten_top,
                    raw_hit=recall_at_k(relevant, raw_top, top_k),
                    rewritten_hit=recall_at_k(relevant, rewritten_top, top_k),
                )
            )
    for name in sorted({row.retriever for row in report.rows}):
        bucket = [row for row in report.rows if row.retriever == name]
        report.per_retriever[name] = {
            "n": float(len(bucket)),
            "raw": float(sum(row.raw_hit for row in bucket)),
            "rewritten": float(sum(row.rewritten_hit for row in bucket)),
            "raw_recall": sum(row.raw_hit for row in bucket) / max(len(bucket), 1),
            "rewritten_recall": sum(row.rewritten_hit for row in bucket) / max(len(bucket), 1),
        }
    for index, half in enumerate(held_out_halves(samples)):
        wanted = {str(sample["id"]) for sample in half}
        rows = [row for row in report.rows if row.sample_id in wanted]
        report.per_half.append(
            {
                "half": index,
                "n": len(rows),
                "raw": sum(row.raw_hit for row in rows),
                "rewritten": sum(row.rewritten_hit for row in rows),
                "passed": all(row.not_lower for row in rows) and bool(rows),
            }
        )
    return report


def comparison_module_path() -> str:
    """Path of this module, so a caller can assert the engine is deployed code."""
    return __file__.replace("\\", "/")


def render_markdown(report: Report, notes: Sequence[str] = ()) -> str:
    """Machine-readable-ish summary: one row per retriever plus the halves."""
    lines = [
        "# 改写 vs 不改写 检索召回率@10 对比报告",
        "",
        "top_k = %d，样例 %d 组，检索实现 %d 个" % (
            report.top_k,
            len({row.sample_id for row in report.rows}),
            len(report.per_retriever),
        ),
        "",
        "| 检索实现 | 不改写命中 | 改写命中 | 不改写召回率 | 改写召回率 | 不低于 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for name, bucket in sorted(report.per_retriever.items()):
        lines.append(
            "| %s | %d / %d | %d / %d | %.4f | %.4f | %d / %d |"
            % (
                name,
                int(bucket["raw"]), int(bucket["n"]),
                int(bucket["rewritten"]), int(bucket["n"]),
                bucket["raw_recall"], bucket["rewritten_recall"],
                report.not_lower, len(report.rows),
            )
        )
    lines += ["", "## 留出两半（奇/偶各半，互不重叠）", ""]
    for half in report.per_half:
        lines.append(
            "- half %d：不改写 %s / 改写 %s（n=%s，pass=%s）"
            % (half["half"], half["raw"], half["rewritten"], half["n"], half["passed"])
        )
    for note in notes:
        lines.append("- " + note)
    return "\n".join(lines) + "\n"