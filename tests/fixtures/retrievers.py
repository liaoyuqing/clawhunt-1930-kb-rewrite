"""Two independent retrieval implementations over the same fictional corpus.

Both rank documents purely from corpus text and the query: neither one is told
which documents are relevant, so a recall difference can only come from the
query itself.  Having two implementations (a plain token-overlap scorer and a
BM25 scorer with corpus-derived IDF) means the AC2 conclusion does not hinge on
one scoring choice.
"""
from __future__ import annotations

import math
from typing import Dict, List, Sequence, Tuple

from fixtures.retriever_stub import CORPUS, Scope, tokenize


class OverlapRetriever:
    """Counts shared tokens between query and document."""

    name = "overlap"

    def rank(self, query: str, scope: Scope, terms: Sequence[str] = (), top_k: int = 10) -> List[str]:
        query_terms = set(tokenize(query))
        for term in terms:
            query_terms |= set(tokenize(term))
        scored: List[Tuple[float, str]] = []
        for doc in CORPUS:
            if not scope.allows(doc):
                continue
            score = float(len(query_terms & set(tokenize(doc["title"] + " " + doc["text"]))))
            if score > 0:
                scored.append((-score, doc["id"]))
        scored.sort()
        return [doc_id for _, doc_id in scored[:top_k]]


class BM25Retriever:
    """BM25 with document frequency and length normalisation from the corpus."""

    name = "bm25"

    def __init__(self, k1: float = 1.5, b: float = 0.75) -> None:
        self.k1 = k1
        self.b = b
        self._docs = {doc["id"]: set(tokenize(doc["title"] + " " + doc["text"])) for doc in CORPUS}
        self._lengths = {doc_id: len(tokens) for doc_id, tokens in self._docs.items()}
        self._avgdl = sum(self._lengths.values()) / max(len(self._lengths), 1)
        self._df: Dict[str, int] = {}
        for tokens in self._docs.values():
            for token in tokens:
                self._df[token] = self._df.get(token, 0) + 1
        self._n = len(self._docs)

    def _idf(self, token: str) -> float:
        df = self._df.get(token, 0)
        return math.log(1.0 + (self._n - df + 0.5) / (df + 0.5))

    def rank(self, query: str, scope: Scope, terms: Sequence[str] = (), top_k: int = 10) -> List[str]:
        query_terms = set(tokenize(query))
        for term in terms:
            query_terms |= set(tokenize(term))
        scored: List[Tuple[float, str]] = []
        for doc in CORPUS:
            if not scope.allows(doc):
                continue
            tokens = self._docs[doc["id"]]
            length = self._lengths[doc["id"]]
            score = 0.0
            for term in query_terms:
                if term not in tokens:
                    continue
                freq = 1.0
                denominator = freq + self.k1 * (1.0 - self.b + self.b * length / self._avgdl)
                score += self._idf(term) * freq * (self.k1 + 1.0) / denominator
            if score > 0:
                scored.append((-score, doc["id"]))
        scored.sort()
        return [doc_id for _, doc_id in scored[:top_k]]


RETRIEVERS = (OverlapRetriever(), BM25Retriever())
