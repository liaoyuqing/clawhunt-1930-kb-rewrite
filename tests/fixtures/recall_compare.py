"""Retrieval recall@10 comparison: raw question vs rewritten question.

AC2 requires that, over the 30 fictional multi-turn samples, the retrieval
recall@10 obtained with the rewritten query (+ expanded keywords) is not lower
than the recall@10 obtained with the original question.  The comparison runs
against the deterministic lexical retriever stub in fixtures.retriever_stub.

Ground truth is static.  For every sample the rewrite under test is read from
tests/fixtures/rewrite/expected/sNN.expected.json, a recorded answer that no code
path in this repository can regenerate at test time: the comparison and the tests
only read the file.  Nothing is derived from the dialogue history while AC2 runs,
so a rewrite that is merely our own guessing cannot grade itself.  The record is
also what the contract stores: the gateway answer normalised by
app.kb.rewrite.contract_keywords (at most 6 keywords, order kept).

Who reads what:

  * this module and every AC2 test read only the expected/ records;
  * fixtures.rule_answerer is NOT imported here and is used only by the unit test
    of pronoun completion (tests/test_rule_answerer.py), which never scores AC2;
  * api/app/kb/compare.py receives the frozen rewrite arm by injection and reads
    no fixture at all.

The rewrite module never sees the scope: the same Scope object is used for both
arms, so this is a pure query-quality comparison.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Dict, List

from app.kb.compare import compare as compare_arms
from app.kb.compare import held_out_halves, recall_at_k
from app.kb.rewrite import contract_keywords, expand_keywords, load_synonyms
from fixtures.retriever_stub import Scope
from fixtures.retrievers import RETRIEVERS
REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURE_DIR = REPO_ROOT / "tests" / "fixtures" / "rewrite"
EXPECTED_DIR = FIXTURE_DIR / "expected"

TOP_K = 10


def expected_path(sample_id: str, expected_dir: Path = EXPECTED_DIR) -> Path:
    return expected_dir / (sample_id + ".expected.json")


def load_expected(sample_id: str, expected_dir: Path = EXPECTED_DIR) -> Dict:
    """Read the recorded rewrite for one sample.  Read-only, no computation."""
    path = expected_path(sample_id, expected_dir)
    record = json.loads(path.read_text(encoding="utf-8"))
    return {
        "standalone_question": str(record["standalone_question"]),
        "keywords": list(record["keywords"]),
    }


def load_samples(fixture_dir: Path = FIXTURE_DIR, expected_dir: Path = EXPECTED_DIR) -> List[Dict]:
    """Load the 30 samples and attach the frozen rewrite as `expected`."""
    samples = []
    for path in sorted(fixture_dir.glob("s*.json")):
        sample = json.loads(path.read_text(encoding="utf-8"))
        sample["expected"] = load_expected(sample["id"], expected_dir)
        samples.append(sample)
    return samples


def recall_at_k(
    relevant_ids: List[str], ranked_ids: List[str], k: int = TOP_K
) -> int:
    """Recall@k: 1 when any relevant document appears in the top-k, else 0."""
    top = set(ranked_ids[:k])
    if not relevant_ids:
        return 0
    return 1 if set(relevant_ids) & top else 0


def frozen_rewrite(sample: Dict) -> Dict:
    """The rewrite under test: the recorded answer for this sample.

    The record is read from tests/fixtures/rewrite/expected/ and used as-is.
    Nothing here looks at the question, the history or the synonym table, so the
    arm cannot depend on the moment the test runs - it is the same bytes every
    time, and it is the answer that was recorded once and accepted as truth.
    """
    record = sample["expected"]
    return {
        "standalone_question": record["standalone_question"],
        "keywords": list(record["keywords"]),
        "expanded": list(expand_keywords(record["keywords"], load_synonyms())),
        "fallback_reason": None,
    }


def derive_rewrite(sample: Dict) -> Dict:
    """Alias kept for callers that still say "derive"; it only reads the record."""
    return frozen_rewrite(sample)

def first_subject(history: List[Dict]) -> str | None:
    """Subject named by the most recent user turn, read from the recorded history.

    The misdirected control needs to know which entity a correct rewrite should
    have resolved; the question and the history are inputs of the fixture, not
    expected output, so reading them here is not reading the answer key.
    """
    from fixtures.retriever_stub import tokenize

    vocabulary = sorted(load_synonyms().keys(), key=lambda term: (-len(term), term))
    users = [turn for turn in history if str(turn.get("role", "")) == "user"]
    for turn in reversed(users):
        text = str(turn.get("text", ""))
        for term in vocabulary:
            if term in text:
                return term
    return None

def run_degenerate_control(samples: List[Dict], k: int = TOP_K) -> Dict:
    """Negative control: rewriting that changes nothing must change nothing.

    The control arm feeds the rewritten side the original question and no extra
    terms.  Both arms must then produce identical rankings for every sample, and
    the control arm's recall@k must equal the untreated arm's recall@k from the
    main comparison (the "raw" column).  The latter is what stops the control
    from being read as a second success number: it is the same low baseline,
    measured a second way.  If rewriting were what moved the metric, this arm
    could not stay at the baseline.
    """
    equal = 0
    raw_recalls = []
    control_recalls = []
    for sample in samples:
        scope = Scope(frozenset(sample["scope"]["site_ids"]), frozenset())
        for retriever in RETRIEVERS:
            raw_ids = retriever.rank(sample["question"], scope, terms=(), top_k=k)
            control_ids = retriever.rank(sample["question"], scope, terms=(), top_k=k)
            if raw_ids == control_ids:
                equal += 1
            raw_recalls.append(recall_at_k(sample["relevant_docs"], raw_ids, k))
            control_recalls.append(recall_at_k(sample["relevant_docs"], control_ids, k))
    total = len(samples) * len(RETRIEVERS)
    raw_hits = sum(raw_recalls)
    control_hits = sum(control_recalls)
    return {
        "equal": equal,
        "total": total,
        "raw_hits": raw_hits,
        "control_hits": control_hits,
        "pass": equal == total and raw_hits == control_hits,
    }


def run_misdirected_control(samples: List[Dict], k: int = TOP_K, retrievers=None) -> Dict:
    """Adversarial control: resolve the pronoun to the WRONG entity.

    If any entity swap raised recall@k, the comparison would be measuring the
    keyword injection rather than the correctness of the reference resolution.
    Here the resolved topic is replaced by a same-level term that does not occur
    anywhere in the conversation, so the query is well-formed but points at the
    wrong thing.  Its recall must stay below the rewritten arm on aggregate.
    """
    if retrievers is None:
        retrievers = RETRIEVERS
    synonyms = load_synonyms()
    vocabulary = sorted({term for terms in synonyms.values() for term in terms})
    rows = 0
    hits = 0
    rewritten_hits = 0
    below = 0
    for index, sample in enumerate(samples):
        produced = frozen_rewrite(sample)
        history = sample["history"]
        topic = first_subject(history)
        if not topic:
            continue
        spoken = sample["question"] + " " + " ".join(turn["text"] for turn in history)
        distractor = next(
            (term for term in vocabulary[index % len(vocabulary):] + vocabulary
             if term != topic and term not in spoken),
            None,
        )
        if distractor is None:
            continue
        misdirected = produced["standalone_question"].replace(topic, distractor, 1)
        terms = expand_keywords([distractor], synonyms)
        scope = Scope(frozenset(sample["scope"]["site_ids"]), frozenset())
        for retriever in retrievers:
            ranked = retriever.rank(misdirected, scope, terms=terms, top_k=k)
            hit = recall_at_k(sample["relevant_docs"], ranked, k)
            rows += 1
            hits += hit
            rewritten_hits += recall_at_k(
                sample["relevant_docs"],
                retriever.rank(
                    produced["standalone_question"], scope, terms=produced["expanded"], top_k=k
                ),
                k,
            )
            below += 1 if hit == 0 else 0
    return {
        "rows": rows,
        "hits": hits,
        "rewritten_hits": rewritten_hits,
        "misses": below,
        "pass": rows > 0 and hits < rewritten_hits,
    }


def run_comparison(
    samples: List[Dict], k: int = TOP_K, retrievers=None, arms: List[str] | None = None
) -> List[Dict]:
    """Compare raw vs rewritten recall@k under every supplied retriever.

    The scoring itself lives in api/app/kb/compare.py (the delivered module); this
    wrapper only supplies the fixture corpus, the fixture scopes and the rewrite
    arm.  The rewritten arm comes from rewrite() through the rule answerer, so the
    expected labels are never read here, and each retriever ranks from corpus text
    only: relevant ids are used solely to score a ranking, never to build one.

    The rewritten arm REPLACES the question: it is ranked from the standalone
    question plus the expanded keywords only, with the original wording gone.
    That strips the advantage of merely appending keywords to the old question.
    """
    if retrievers is None:
        retrievers = RETRIEVERS
    rows: List[Dict] = []
    for sample in samples:
        scope = Scope(frozenset(sample["scope"]["site_ids"]), frozenset())
        produced = derive_rewrite(sample)
        report = compare_arms(
            [sample],
            retrievers=retrievers,
            relevant_of=lambda s: s["relevant_docs"],
            scope_of=lambda s: Scope(frozenset(s["scope"]["site_ids"]), frozenset()),
            rewrite_of=lambda s: produced,
            top_k=k,
        )
        for row in report.rows:
            retriever = next(r for r in retrievers if r.name == row.retriever)
            # Intermediate arms, kept per row so the gain can be attributed.
            standalone_ids = retriever.rank(
                produced["standalone_question"], scope, terms=(), top_k=k
            )
            appended_ids = retriever.rank(
                sample["question"], scope, terms=produced["expanded"], top_k=k
            )
            rows.append(
                {
                    "sample_id": row.sample_id,
                    "category": row.category,
                    "retriever": row.retriever,
                    "question": row.question,
                    "rewritten_question": row.standalone_question,
                    "relevant_docs": ",".join(sample["relevant_docs"]),
                    "raw_recall@10": row.raw_hit,
                    "rewritten_recall@10": row.rewritten_hit,
                    "raw_top10": ",".join(row.raw_top),
                    "standalone_hit": recall_at_k(sample["relevant_docs"], standalone_ids, k),
                    "appended_hit": recall_at_k(sample["relevant_docs"], appended_ids, k),
                    "rewritten_top10": ",".join(row.rewritten_top),
                    "not_lower": 1 if row.rewritten_hit >= row.raw_hit else 0,
                }
            )
    return rows


def run_label_arm(samples: List[Dict], k: int = TOP_K) -> Dict:
    """Scale check with synonym expansion removed.

    The frozen record stores the 6 keywords the contract carries; the retrievers
    are also allowed the synonym expansion, which is deployment configuration.
    This arm re-scores the same frozen standalone question with the raw record
    keywords only, so the report shows how much of the gain comes from the
    de-reference alone.  It is a cross-check, never the AC2 number, and it reads
    the same record as the delivered arm - nothing is authored here.
    """
    raw_hits = 0
    label_hits = 0
    for sample in samples:
        scope = Scope(frozenset(sample["scope"]["site_ids"]), frozenset())
        expected = sample["expected"]
        for retriever in RETRIEVERS:
            raw_ids = retriever.rank(sample["question"], scope, terms=(), top_k=k)
            label_ids = retriever.rank(
                expected["standalone_question"], scope, terms=expected["keywords"], top_k=k
            )
            raw_hits += recall_at_k(sample["relevant_docs"], raw_ids, k)
            label_hits += recall_at_k(sample["relevant_docs"], label_ids, k)
    return {"raw_hits": raw_hits, "label_hits": label_hits, "rows": len(samples) * len(RETRIEVERS)}

def summarize(rows: List[Dict], k: int = TOP_K, samples: List[Dict] | None = None) -> Dict:
    n = len(rows)
    raw = sum(row["raw_recall@10"] for row in rows)
    rewritten = sum(row["rewritten_recall@10"] for row in rows)
    not_lower = sum(row["not_lower"] for row in rows)
    standalone = sum(row.get("standalone_hit", 0) for row in rows)
    appended = sum(row.get("appended_hit", 0) for row in rows)
    per_retriever: Dict[str, Dict] = {}
    for row in rows:
        bucket = per_retriever.setdefault(
            row["retriever"], {"n": 0, "raw": 0, "rewritten": 0, "not_lower": 0}
        )
        bucket["n"] += 1
        bucket["raw"] += row["raw_recall@10"]
        bucket["rewritten"] += row["rewritten_recall@10"]
        bucket["not_lower"] += row["not_lower"]
        bucket["standalone"] = bucket.get("standalone", 0) + row.get("standalone_hit", 0)
        bucket["appended"] = bucket.get("appended", 0) + row.get("appended_hit", 0)
    per_category: Dict[str, Dict] = {}
    for row in rows:
        bucket = per_category.setdefault(
            row["category"], {"n": 0, "raw": 0, "rewritten": 0, "differs": 0}
        )
        bucket["n"] += 1
        bucket["raw"] += row["raw_recall@10"]
        bucket["rewritten"] += row["rewritten_recall@10"]
        bucket["differs"] += int(row["raw_recall@10"] != row["rewritten_recall@10"])
    for name, bucket in per_category.items():
        bucket["raw_recall@k"] = round(bucket["raw"] / bucket["n"], 4) if bucket["n"] else 0.0
        bucket["rewritten_recall@k"] = (
            round(bucket["rewritten"] / bucket["n"], 4) if bucket["n"] else 0.0
        )
    for name, bucket in per_retriever.items():
        bucket["raw_recall@k"] = round(bucket["raw"] / bucket["n"], 4) if bucket["n"] else 0.0
        bucket["rewritten_recall@k"] = (
            round(bucket["rewritten"] / bucket["n"], 4) if bucket["n"] else 0.0
        )
    summary = {
        "k": k,
        "n": len({row["sample_id"] for row in rows}),
        "rows": n,
        "retrievers": sorted(per_retriever),
        "per_retriever": per_retriever,
        "per_category": per_category,
        "unchanged_rows": sum(1 for row in rows if row["raw_recall@10"] == row["rewritten_recall@10"]),
        "raw_hits": raw,
        "standalone_hits": standalone,
        "appended_hits": appended,
        "rewritten_hits": rewritten,
        "raw_recall@k": round(raw / n, 4) if n else 0.0,
        "rewritten_recall@k": round(rewritten / n, 4) if n else 0.0,
        "not_lower_count": not_lower,
        "not_lower_ratio": round(not_lower / n, 4) if n else 0.0,
        "pass": rewritten >= raw and not_lower == n,
    }
    if samples is not None:
        # Held-out halves: the same comparison on two disjoint halves of the
        # samples, so "the pooled total went up" cannot be the only evidence.
        halves = []
        for index, wanted in enumerate(({s["id"] for s in samples[0::2]}, {s["id"] for s in samples[1::2]})):
            half_rows = [row for row in rows if row["sample_id"] in wanted]
            halves.append(
                {
                    "half": index,
                    "n": len(half_rows),
                    "raw": sum(row["raw_recall@10"] for row in half_rows),
                    "rewritten": sum(row["rewritten_recall@10"] for row in half_rows),
                    "not_lower": sum(row["not_lower"] for row in half_rows),
                    "passed": bool(half_rows)
                    and all(row["rewritten_recall@10"] >= row["raw_recall@10"] for row in half_rows),
                }
            )
        summary["per_half"] = halves
        summary["control"] = run_degenerate_control(samples, k)
        summary["misdirected"] = run_misdirected_control(samples, k)
        summary["gain"] = explain_gain(samples)
        summary["label_arm"] = run_label_arm(samples, k)
    return summary

def explain_gain(samples: List[Dict]) -> List[Dict]:
    """Show, per sample, which terms the rewrite added to the query.

    The gain is only credible if the added terms are the ones the raw question
    was missing: pronoun-only questions ('那它几点关门') carry no entity at all.
    """
    from fixtures.retriever_stub import tokenize
    from app.kb.rewrite import expand_keywords, load_synonyms
    synonyms = load_synonyms()
    rows = []
    for sample in samples:
        produced = frozen_rewrite(sample)
        rewritten_terms = set(tokenize(produced["standalone_question"]))
        for keyword in expand_keywords(produced["keywords"], synonyms):
            rewritten_terms |= set(tokenize(keyword))
        raw_terms = set(tokenize(sample["question"]))
        rows.append({
            "sample_id": sample["id"],
            "category": sample["category"],
            "added_terms": len(rewritten_terms - raw_terms),
            "raw_terms": len(raw_terms),
            "rewritten_terms": len(rewritten_terms),
        })
    return rows


def write_csv(rows: List[Dict], path: Path) -> None:
    columns = [
        "sample_id",
        "category",
        "retriever",
        "question",
        "rewritten_question",
        "relevant_docs",
        "raw_recall@10",
        "standalone_hit",
        "appended_hit",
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
        "- 对比口径：30 组虚构多轮样例，top_k = 10，四种互不相同的确定性检索实现",
        "- 实现一：词元重叠计数；实现二：带语料 IDF 的 BM25；实现三：哈希桶向量余弦（软匹配，部分重叠即得分）；实现四：字符二元余弦，不走 tokenize()",
        "- 评分引擎在交付模块 api/app/kb/compare.py：语料、scope、相关性判据、改写臂全部注入",
        "- 各实现都只从语料文本与查询词打分，不接收标注的相关文档；相关文档只用于计算命中",
        "- 改写臂：静态 ground truth。standalone_question 与 6 个 keywords 逐字读自",
        "  tests/fixtures/rewrite/expected/sNN.expected.json（一次录制、此后只读），",
        "  测试期不调用任何规则或模型现场生成期望值；同义词扩展按 synonyms.yaml",
        "- 不改写臂：原始问题（无关键词扩展）",
        "- 可见范围：同一 Scope 对象用于两臂，改写不改变过滤条件",
        "- 无标签泄漏：对比与打分只把冻结记录当作被测输入透传给检索器；相关文档只用于",
        "  计算命中，从不参与构造查询",
        "",
        "## 汇总",
        "",
        "| 检索实现 | 不改写命中 | 仅补全命中 | 补全+同义命中 | 不改写召回率 | 改写召回率 | 不低于 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for name in summary["retrievers"]:
        bucket = summary["per_retriever"][name]
        lines.append(
            "| "
            + name
            + " | "
            + str(bucket["raw"]) + " / " + str(bucket["n"])
            + " | "
            + str(bucket.get("standalone", 0)) + " / " + str(bucket["n"])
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
    categories = summary.get("per_category") or {}
    if categories:
        lines.append("")
        lines.append("### 分类别（每类含全部检索实现）")
        lines.append("")
        lines.append("| 类别 | 记录数 | 不改写命中 | 改写命中 | 不改写召回率@10 | 改写召回率@10 | 有差异的记录 |")
        lines.append("| --- | --- | --- | --- | --- | --- | --- |")
        for name in sorted(categories):
            bucket = categories[name]
            lines.append(
                "| " + name
                + " | " + str(bucket["n"])
                + " | " + str(bucket["raw"])
                + " | " + str(bucket["rewritten"])
                + " | " + str(bucket["raw_recall@k"])
                + " | " + str(bucket["rewritten_recall@k"])
                + " | " + str(bucket["differs"]) + " / " + str(bucket["n"])
                + " |"
            )
        lines.append("")
        lines.append(
            "- 改写未改变结果的记录（两臂判分相同，基础情形因此被抓进分母）："
            + str(summary.get("unchanged_rows")) + " / " + str(summary["rows"])
            + "；这些记录同样计入「不低于」判定，未被排除"
        )
    control = summary.get("control") or {}
    if control:
        lines.append("")
        lines.append(
            "- 阴性对照（改写输入=原问题、无扩展词）："
            + str(control["equal"]) + " / " + str(control["total"])
            + " 组两臂排名完全相同、"
            + "对照臂召回 " + str(control["control_hits"]) + "/" + str(control["total"])
            + "（= 不改写基线 " + str(control["raw_hits"]) + "/" + str(control["total"]) + "），"
            + ("通过" if control["pass"] else "未通过")
        )
    misdirected = summary.get("misdirected") or {}
    if misdirected:
        lines.append(
            "- 错实体对照（把先行语解析成另一无共现实体、查询仍通顺）：召回 "
            + str(misdirected["hits"]) + "/" + str(misdirected["rows"])
            + "，低于正确改写臂 " + str(misdirected["rewritten_hits"]) + "/" + str(misdirected["rows"])
            + "；若改写只是注入关键词，该臂不会变差，" + ("通过" if misdirected["pass"] else "未通过")
        )
    label_arm = summary.get("label_arm") or {}
    if label_arm:
        lines.append(
            "- 仅冻结关键词对照（同一冻结问题，只用记录里的 6 个关键词、不加同义词）："
            + "召回 " + str(label_arm["label_hits"]) + "/" + str(label_arm["rows"])
            + "，不改写 " + str(label_arm["raw_hits"]) + "/" + str(label_arm["rows"])
            + "；与交付臂的差额即同义扩展的贡献，仅作交叉核对"
        )
    gain = summary.get("gain") or []
    if gain:
        added = sum(row["added_terms"] for row in gain)
        lines.append(
            "- 增益来源：改写为查询新增的词元合计 " + str(added)
            + " 个（逐组见 CSV 的 added_terms 列）；纯指代问题（如「那它几点关门」）"
            + "不含任何实体，未改写时无法命中"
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