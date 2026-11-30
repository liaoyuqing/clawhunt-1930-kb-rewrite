"""Delivery copy of the offline rule answerer.

The comparison report has to be reproducible from the repository alone.  This
module is that answerer, expressed only from the public contract: a dummy model
gateway object whose `complete()` answers the rendered prompt.  It reads the
question and the dialogue history, plus the synonym table, and nothing else.

Two layers live here:

  * `RulePrompter` - a gateway-shaped object.  The point of keeping the call
    path production-shaped is that a reviewer can swap it for the real S5-GW
    client without touching the module under test.
  * `answer(prompt)` - the pure text function behind it: prompt in, JSON out.

Rules (deliberately few and auditable):

1. Coreference: a pronoun in the question (it / this / that / there / the said)
   is replaced by the topic entity of the most recent *user* turn.  The entity
   vocabulary is the synonym table, so the rule follows a config file.
2. Fee questions: when the question asks about a fee and the recent topic turn
   names a transactional action (report lost / book / reserve / borrow), the
   action is appended to the entity, because the fee attaches to the action.
3. Keywords: vocabulary hits in the rewritten question, then word chunks of it,
   de-duplicated and capped.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Dict, List, Sequence

import yaml

from app.kb.rewrite import expand_keywords, load_synonyms
from fixtures.gw_stub import extract_current_question, extract_history

DEFAULT_SYNONYMS = Path(__file__).resolve().parents[2] / "api" / "app" / "kb" / "synonyms.yaml"

PRONOUNS = ("这个", "那个", "它", "那儿", "这儿", "那里", "这里", "该")
PREFIXES = ("那", "这")
ACTION_GROUPS = {"booking", "checkout", "opening", "closing", "capacity", "fee"}
FEE_MARKERS = ("收费", "手续费", "费用", "价格")
TRANSACTIONS = ("挂失", "预约", "预订", "借阅")
STOPWORDS = {"怎么", "如何", "什么", "多少", "几点", "可以", "能", "要", "的", "吗", "呢", "有", "在"}


def _groups(path: Path = DEFAULT_SYNONYMS) -> List[Dict]:
    return list((yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("groups") or [])


def subject_terms(path: Path = DEFAULT_SYNONYMS) -> List[str]:
    """Vocabulary terms of the noun groups: possible pronoun subjects."""
    terms: List[str] = []
    for group in _groups(path):
        if str(group.get("id", "")) in ACTION_GROUPS:
            continue
        terms.extend(str(term) for term in group.get("terms") or [])
    return _sorted_terms(terms)


def _sorted_terms(terms: Sequence[str]) -> List[str]:
    # Longest first, then lexical: set iteration order differs per process.
    return sorted(set(terms), key=lambda term: (-len(term), term))


def entity_in(text: str, terms: Sequence[str]) -> str | None:
    for term in terms:
        if term in text:
            return term
    return None


def topic_of(history: Sequence[Dict], terms: Sequence[str]) -> str | None:
    """Subject of the most recent user turn (assistant turns may name others)."""
    turns = list(history)
    users = [turn for turn in turns if str(turn.get("role", "")) == "user"]
    for pool in (users, turns):
        for turn in reversed(pool):
            found = entity_in(str(turn.get("text", "")), terms)
            if found:
                return found
    return None


def answer(question: str, history: Sequence[Dict] | None = None) -> Dict:
    """Rewrite with rules only: same JSON shape the model is asked to return."""
    terms = subject_terms()
    history = list(history or [])
    standalone = question
    topic = topic_of(history, terms) if history else None
    if topic:
        for pronoun in PRONOUNS:
            if pronoun in standalone:
                standalone = standalone.replace(pronoun, topic, 1)
                for prefix in PREFIXES:  # "there -> <room>" keeps no demonstrative
                    if standalone.startswith(prefix + topic):
                        standalone = standalone[len(prefix):]
                        break
                break
        if any(marker in question for marker in FEE_MARKERS):
            recent = " ".join(str(turn.get("text", "")) for turn in history[-2:])
            chosen = topic
            for action in TRANSACTIONS:
                if action in recent and action not in standalone:
                    chosen = topic + action
                    break
            standalone = standalone.replace(topic, chosen, 1)
    keywords: List[str] = []
    for term in _sorted_terms(load_synonyms().keys()):
        if term in standalone and term not in keywords:
            keywords.append(term)
    for chunk in re.findall(r"[\u4e00-\u9fff]{2,}", standalone):
        if chunk in STOPWORDS or chunk in keywords:
            continue
        keywords.append(chunk)
    return {"standalone_question": standalone, "keywords": keywords[:6]}


def answer_prompt(prompt: str) -> str:
    """Prompt text in, JSON text out - what a gateway client returns."""
    question = extract_current_question(prompt) or ""
    history = extract_history(prompt)
    return json.dumps(answer(question, history), ensure_ascii=False)


class RulePrompter:
    """Gateway-shaped stand-in: plug it where the S5-GW client would go."""

    def __init__(self) -> None:
        self.calls: List[Dict] = []

    def complete(self, prompt: str, *, timeout_ms: int) -> str:
        self.calls.append({"prompt_chars": len(prompt), "timeout_ms": timeout_ms})
        return answer_prompt(prompt)