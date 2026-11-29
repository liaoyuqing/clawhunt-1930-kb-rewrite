"""Retrieval recall@10 comparison: raw question vs rewritten question.

AC2 requires that, over the 30 fictional multi-turn samples, the retrieval
recall@10 obtained with the rewritten query (+ expanded keywords) is not lower
than the recall@10 obtained with the original question.  The comparison runs
against the deterministic lexical retriever stub in fixtures.retriever_stub.

The rewrite module never sees the scope: the same Scope object is used for both
arms, so this is a pure query-quality comparison.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Dict, List

from fixtures.retriever_stub import Scope
from fixtures.retrievers import RETRIEVERS

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURE_DIR = REPO_ROOT / "tests" / "fixtures" / "rewrite"

TOP_K = 10


def load_samples(fixture_dir: Path = FIXTURE_DIR) -> List[Dict]:
    samples = []
    for path in sorted(fixture_dir.glob("s*.json")):
        samples.append(json.loads(path.read_text(encoding="utf-8")))
    return samples


def recall_at_k(
    relevant_ids: List[str], ranked_ids: List[str], k: int = TOP_K
) -> int:
    """Recall@k: 1 when any relevant document appears in the top-k, else 0."""
    top = set(ranked_ids[:k])
    if not relevant_ids:
        return 0
    return 1 if set(relevant_ids) & top else 0


def run_comparison(samples: List[Dict], k: int = TOP_K, retrievers=None) -> List[Dict]:
    """Compare raw vs rewritten recall@k under every supplied retriever.

    Each retriever ranks from corpus text only; the relevant document ids come
    from the sample and are used solely to score the ranking, never to build it.
    """
    if retrievers is None:
        retrievers = RETRIEVERS
    rows: List[Dict] = []
    for sample in samples:
        scope = Scope(frozenset(sample["scope"]["site_ids"]), frozenset())
        for retriever in retrievers:
            raw_ids = retriever.rank(sample["question"], scope, terms=(), top_k=k)
            rewritten_ids = retriever.rank(
                sample["expected"]["standalone_question"],
                scope,
                terms=sample["expected"]["keywords"],
                top_k=k,
            )
            raw_recall = recall_at_k(sample["relevant_docs"], raw_ids, k)
            rewritten_recall = recall_at_k(sample["relevant_docs"], rewritten_ids, k)
            rows.append(
                {
                    "sample_id": sample["id"],
                    "category": sample["category"],
                    "retriever": retriever.name,
                    "question": sample["question"],
                    "rewritten_question": sample["expected"]["standalone_question"],
                    "relevant_docs": ",".join(sample["relevant_docs"]),
                    "raw_recall@10": raw_recall,
                    "rewritten_recall@10": rewritten_recall,
                    "raw_top10": ",".join(raw_ids),
                    "rewritten_top10": ",".join(rewritten_ids),
                    "not_lower": 1 if rewritten_recall >= raw_recall else 0,
                }
            )
    return rows


def summarize(rows: List[Dict], k: int = TOP_K) -> Dict:
    n = len(rows)
    raw = sum(row["raw_recall@10"] for row in rows)
    rewritten = sum(row["rewritten_recall@10"] for row in rows)
    not_lower = sum(row["not_lower"] for row in rows)
    per_retriever: Dict[str, Dict] = {}
    for row in rows:
        bucket = per_retriever.setdefault(
            row["retriever"], {"n": 0, "raw": 0, "rewritten": 0, "not_lower": 0}
        )
        bucket["n"] += 1
        bucket["raw"] += row["raw_recall@10"]
        bucket["rewritten"] += row["rewritten_recall@10"]
        bucket["not_lower"] += row["not_lower"]
    for name, bucket in per_retriever.items():
        bucket["raw_recall@k"] = round(bucket["raw"] / bucket["n"], 4) if bucket["n"] else 0.0
        bucket["rewritten_recall@k"] = (
            round(bucket["rewritten"] / bucket["n"], 4) if bucket["n"] else 0.0
        )
    return {
        "k": k,
        "n": len({row["sample_id"] for row in rows}),
        "rows": n,
        "retrievers": sorted(per_retriever),
        "per_retriever": per_retriever,
        "raw_hits": raw,
        "rewritten_hits": rewritten,
        "raw_recall@k": round(raw / n, 4) if n else 0.0,
        "rewritten_recall@k": round(rewritten / n, 4) if n else 0.0,
        "not_lower_count": not_lower,
        "not_lower_ratio": round(not_lower / n, 4) if n else 0.0,
        "pass": rewritten >= raw and not_lower == n,
    }

def write_csv(rows: List[Dict], path: Path) -> None:
    columns = [
        "sample_id",
        "category",
        "retriever",
        "question",
        "rewritten_question",
        "relevant_docs",
        "raw_recall@10",
        "rewritten_recall@10",
        "raw_top10",
        "rewritten_top10",
        "not_lower",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def write_markdown(rows: List[Dict], summary: Dict, path: Path) -> None:
    lines = [
        "# 改写 vs 不改写 检索召回率@10 对比报告",
        "",
        "- 对比口径：30 组虚构多轮样例，top_k = 10，两种互不相同的确定性检索实现",
        "- 检索实现一：词元重叠计数；检索实现二：带语料 IDF 的 BM25",
        "- 两种实现都只从语料文本与查询词打分，不接收标注的相关文档；相关文档只用于计算命中",
        "- 改写臂：改写后的独立问题 + 按同义词表扩展后的关键词",
        "- 不改写臂：原始问题（无关键词扩展）",
        "- 可见范围：同一 Scope 对象用于两臂，改写不改变过滤条件",
        "",
        "## 汇总",
        "",
        "| 检索实现 | 不改写命中 | 改写命中 | 不改写召回率@10 | 改写召回率@10 | 不低于记录数 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for name in summary["retrievers"]:
        bucket = summary["per_retriever"][name]
        lines.append(
            "| "
            + name
            + " | "
            + str(bucket["raw"]) + " / " + str(bucket["n"])
            + " | "
            + str(bucket["rewritten"]) + " / " + str(bucket["n"])
            + " | "
            + str(bucket["raw_recall@k"])
            + " | "
            + str(bucket["rewritten_recall@k"])
            + " | "
            + str(bucket["not_lower"]) + " / " + str(bucket["n"])
            + " |"
        )
    lines.extend([
        "",
        "- 明细行数：" + str(summary["rows"]) + "（" + str(summary["n"]) + " 组样例 × "
        + str(len(summary["retrievers"])) + " 种检索实现）",
        "- 改写后召回率@10 不低于不改写的记录数："
        + str(summary["not_lower_count"]) + " / " + str(summary["rows"]),
        "- 结论：" + ("达标" if summary["pass"] else "未达标"),
        "",
        "## 逐组明细",
        "",
        "| 样例 | 类别 | 检索实现 | 原始问题 | 改写后问题 | 相关文档 | 不改写@10 | 改写@10 | 达标 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ])
    for row in rows:
        lines.append(
            "| "
            + row["sample_id"]
            + " | "
            + row["category"]
            + " | "
            + row["retriever"]
            + " | "
            + row["question"]
            + " | "
            + row["rewritten_question"]
            + " | "
            + row["relevant_docs"]
            + " | "
            + str(row["raw_recall@10"])
            + " | "
            + str(row["rewritten_recall@10"])
            + " | "
            + ("是" if row["not_lower"] else "否")
            + " |"
        )
    lines.append("")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
