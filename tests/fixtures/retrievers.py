"""Independent retrieval implementations over the same fictional corpus.

Both rank documents purely from corpus text and the query: neither one is told
which documents are relevant, so a recall difference can only come from the
query itself.  Having two implementations (a plain token-overlap scorer and a
BM25 scorer with corpus-derived IDF) means the AC2 conclusion does not hinge on
one scoring choice.
"""
from __future__ import annotations

import hashlib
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


class HashVectorRetriever:
    """Cosine similarity over hashed character/token buckets (a soft matcher).

    Unlike the other two implementations this one does not need an exact token
    match: partially overlapping documents still get a positive score.  It is
    the least favourable setting for a rewrite, because a soft matcher already
    returns something for a pronoun-only query, so keeping the recall floor here
    is a stronger claim than on a strict scorer.
    """

    name = "hashvec"
    DIM = 256

    @staticmethod
    def _bucket(token: str) -> int:
        # hashlib, not hash(): the builtin is salted per process, which would
        # make the committed evidence differ between runs.
        digest = hashlib.blake2b(token.encode("utf-8"), digest_size=4).digest()
        return int.from_bytes(digest, "big") % HashVectorRetriever.DIM

    def _vector(self, text: str) -> Dict[int, float]:
        vector: Dict[int, float] = {}
        for token in tokenize(text):
            bucket = self._bucket(token)
            vector[bucket] = vector.get(bucket, 0.0) + 1.0
        return vector

    @staticmethod
    def _cosine(a: Dict[int, float], b: Dict[int, float]) -> float:
        if not a or not b:
            return 0.0
        dot = sum(value * b.get(key, 0.0) for key, value in a.items())
        norm_a = math.sqrt(sum(value * value for value in a.values()))
        norm_b = math.sqrt(sum(value * value for value in b.values()))
        return dot / (norm_a * norm_b) if norm_a and norm_b else 0.0

    def __init__(self) -> None:
        # A stable digest keeps corpus and query vectors in the same bucketing
        # space and makes the run reproducible across processes.
        self._docs = {
            doc["id"]: self._vector(doc["title"] + " " + doc["text"]) for doc in CORPUS
        }

    def rank(self, query: str, scope: Scope, terms: Sequence[str] = (), top_k: int = 10) -> List[str]:
        text = query + " " + " ".join(terms)
        query_vector = self._vector(text)
        scored: List[Tuple[float, str]] = []
        for doc in CORPUS:
            if not scope.allows(doc):
                continue
            score = self._cosine(query_vector, self._docs[doc["id"]])
            if score > 0:
                scored.append((-score, doc["id"]))
        scored.sort()
        return [doc_id for _, doc_id in scored[:top_k]]


class CharNgramRetriever:
    """Character-bigram cosine that deliberately shares no code with tokenize().

    The other implementations all tokenize through fixtures.retriever_stub.tokenize,
    which also splits the rewritten question and its keywords, so a reviewer can
    fairly ask whether the gain is an artefact of one tokenizer agreeing with
    itself.  This implementation builds its own character-bigram vectors straight
    from the strings, so it sees the query only as raw text: if the rewrite still
    does not lose here, the gain is not tokenizer collusion.
    """

    name = "chargram"
    DIM = 512
    # Any shared character pair counts: a soft matcher is the harshest setting
    # for a rewrite, because the raw pronoun-only question already scores there.
    MIN_SCORE = 0.0

    @staticmethod
    def _grams(text: str) -> Dict[int, float]:
        # Own character n-grams, no tokenize(), no shared vocabulary.
        chars = [ch for ch in text if not ch.isspace()]
        grams = [chars[i] + chars[i + 1] for i in range(len(chars) - 1)]
        vector: Dict[int, float] = {}
        for gram in grams:
            bucket = int.from_bytes(
                hashlib.blake2b(gram.encode("utf-8"), digest_size=4).digest(), "big"
            ) % CharNgramRetriever.DIM
            vector[bucket] = vector.get(bucket, 0.0) + 1.0
        return vector

    def __init__(self) -> None:
        self._docs = {
            doc["id"]: self._grams(doc["title"] + " " + doc["text"]) for doc in CORPUS
        }

    def rank(self, query: str, scope: Scope, terms: Sequence[str] = (), top_k: int = 10) -> List[str]:
        query_vector = self._grams(query + " " + " ".join(terms))
        scored: List[Tuple[float, str]] = []
        for doc in CORPUS:
            if not scope.allows(doc):
                continue
            score = HashVectorRetriever._cosine(query_vector, self._docs[doc["id"]])
            if score > CharNgramRetriever.MIN_SCORE:
                scored.append((-score, doc["id"]))
        scored.sort()
        return [doc_id for _, doc_id in scored[:top_k]]


RETRIEVERS = (OverlapRetriever(), BM25Retriever(), HashVectorRetriever(), CharNgramRetriever())