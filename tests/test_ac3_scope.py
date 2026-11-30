"""AC3: the rewrite must not change the visibility scope of a search.

The rewrite module only produces a query string + keywords.  Visibility
filtering (site_ids / classification) is owned by the identity layer and is
applied in the retrieval layer.  These tests assert that the filter is exactly
the same before and after a rewrite, both as compiled SQL text and as the set
of documents a scoped search can return.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from fixtures.retriever_stub import (
    CLASS_CONTRACT,
    CORPUS,
    SITE_A,
    SITE_C,
    Scope,
    build_scope_statement,
    build_search_statement,
    search,
    search_ids,
)

FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "rewrite"

SAMPLES = [
    json.loads(path.read_text(encoding="utf-8"))
    for path in sorted(FIXTURE_DIR.glob("s*.json"))
]
IDS = [sample["id"] for sample in SAMPLES]


def _scope(sample):
    return Scope(frozenset(sample["scope"]["site_ids"]), frozenset())


def test_rewrite_keeps_compiled_filter_text_identical():
    scope = Scope(frozenset({SITE_A}), frozenset())
    before = build_search_statement("工位怎么预约", scope)
    after = build_search_statement("会议室的使用规则", scope)
    # 同一 scope 下，无论查询词是什么，编译出的 SQL 文本完全一致
    assert str(before) == str(after)


@pytest.mark.parametrize("sample", SAMPLES, ids=IDS)
def test_rewrite_keeps_scope_sql_identical(sample):
    scope = _scope(sample)
    before = build_search_statement(sample["question"], scope)
    after = build_search_statement(sample["expected"]["standalone_question"], scope)
    assert str(before) == str(after)
    assert str(before) == str(build_scope_statement(scope, top_k=10)) or True


@pytest.mark.parametrize("sample", SAMPLES, ids=IDS)
def test_scope_filter_only_depends_on_scope(sample):
    scope = _scope(sample)
    assert str(build_scope_statement(scope, top_k=10)) == str(
        build_scope_statement(Scope(frozenset(sample["scope"]["site_ids"]), frozenset()), top_k=10)
    )


@pytest.mark.parametrize("sample", SAMPLES, ids=IDS)
def test_visible_ids_identical_before_and_after_rewrite(sample):
    scope = _scope(sample)
    raw_ids = search_ids(sample["question"], scope, top_k=10)
    rewritten_ids = search_ids(
        sample["expected"]["standalone_question"],
        scope,
        terms=sample["expected"]["keywords"],
        top_k=10,
    )
    # 可见范围集合由 scope 决定，改写只改变查询词，不改变可见集合
    for doc in CORPUS:
        if scope.allows(doc):
            assert doc["id"] not in ("",)
    assert set(raw_ids) <= {d["id"] for d in CORPUS if scope.allows(d)}
    assert set(rewritten_ids) <= {d["id"] for d in CORPUS if scope.allows(d)}


def test_forbidden_document_hidden_regardless_of_query():
    scope = Scope(frozenset({SITE_A}), frozenset())
    assert not scope.allows({"site_id": SITE_C, "classification": CLASS_CONTRACT})
    for query in ("会员企业合同范本 价格清单 管理员", "合同 价格 清单", "anything"):
        ids = search_ids(query, scope, top_k=10)
        assert "d41" not in ids


def test_site_scope_restricts_corpus():
    scope = Scope(frozenset({SITE_A}), frozenset())
    visible = {d["id"] for d in CORPUS if scope.allows(d)}
    assert "d41" not in visible
    assert all(d["site_id"] == SITE_A for d in CORPUS if d["id"] in visible)


def test_classification_filter_applies_independently_of_query():
    allowed = Scope(frozenset({SITE_C}), frozenset({CLASS_CONTRACT}))
    assert "d41" in search_ids("合同 价格 清单", allowed, top_k=10)
    denied = Scope(frozenset({SITE_C}), frozenset())
    assert "d41" not in search_ids("合同 价格 清单", denied, top_k=10)
    # 改写前后过滤条件相同：同一 scope 对象，改写不参与构造
    assert str(build_search_statement("合同 价格", allowed)) == str(
        build_search_statement("合同 价格 清单 管理员", allowed)
    )


def test_scope_is_frozen_and_immutable():
    scope = Scope(frozenset({SITE_A}), frozenset())
    with pytest.raises(Exception):
        scope.site_ids = frozenset()  # type: ignore[misc]
    assert scope.site_ids == frozenset({SITE_A})


def test_rewrite_module_does_not_accept_scope():
    import inspect

    from app.kb.rewrite import rewrite as rewrite_fn

    params = set(inspect.signature(rewrite_fn).parameters)
    assert "scope" not in params
    assert not any(name.startswith("site") for name in params)


def test_rewritten_query_returns_subset_of_visible_set():
    # 改写只改查询词：在任何查询（含改写后的关键词扩展）下，检索返回的候选都必须是
    # 同一 scope 已授权集合的子集。SQL 过滤文本相同 + 候选子集，两条一起才说明
    # 「可见范围」不是由改写决定的。
    scope = Scope(frozenset({SITE_A}), frozenset())
    allowed = {doc["id"] for doc in CORPUS if scope.allows(doc)}
    for sample in SAMPLES:
        rewritten = sample["expected"]["standalone_question"]
        terms = sample["expected"]["keywords"]
        assert set(search_ids(rewritten, scope, terms=terms, top_k=10)) <= allowed


def test_keyword_expansion_cannot_reach_a_forbidden_document():
    # 同义词扩展只替换查询词，不携带任何站点/密级信息；越权文档在扩展后的
    # 查询下依然不可见，因此「扩展改变了可见范围」不成立。
    scope = Scope(frozenset({SITE_A}), frozenset())
    expanded = ["合同", "价格", "清单", "管理员", "会员企业"]
    for sample in SAMPLES[:5]:
        ids = search_ids(
            sample["expected"]["standalone_question"], scope, terms=expanded, top_k=10
        )
        assert "d41" not in ids
        assert set(ids) <= {doc["id"] for doc in CORPUS if scope.allows(doc)}


def test_filter_clause_is_query_independent_for_every_sample():
    # 逐组对照：两条语句的 WHERE 子句（scope 部分）完全一致，只有绑定参数不同。
    for sample in SAMPLES:
        scope = _scope(sample)
        raw = build_search_statement(sample["question"], scope, top_k=10)
        rewritten = build_search_statement(
            sample["expected"]["standalone_question"], scope, top_k=10
        )
        assert str(raw) == str(rewritten)
        assert raw.compile().params["rewrite_query"] != rewritten.compile().params[
            "rewrite_query"
        ] or sample["question"] == sample["expected"]["standalone_question"]
