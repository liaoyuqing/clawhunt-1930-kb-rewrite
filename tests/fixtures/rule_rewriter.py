"""Deterministic offline stand-in for the S5-GW rewrite model.

The real product asks a model gateway to rewrite the question.  Because S5-GW
is not reachable from this delivery environment, this module implements the
same contract locally with explicit, auditable rules, so the recall comparison
can be reproduced without a network call and without copying the fixture
labels: the rules only read the dialogue history, the question and synonyms.yaml.

Rules:
1. Pronoun resolution: a demonstrative or pronoun in the question (它/这个/
   那儿/该...) is replaced by the topic entity of the most recent history turn,
    where the entity vocabulary is the synonym table (a config file).
2. Transaction carry-over: when the question asks about a fee or deposit
   (收费/手续费/费用/押金/价格) and the topic turn mentions a transactional
   action (挂失/预约/预订/借阅), the action is inserted after the entity,
   because the fee attaches to that action rather than to the venue itself.
3. Keyword extraction: every entity and content word of the rewritten
   question that appears in the vocabulary becomes a model keyword.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Sequence

import yaml

SYNONYMS_PATH = Path(__file__).resolve().parents[2] / 'api' / 'app' / 'kb' / 'synonyms.yaml'

PRONOUNS = ('这个', '那个', '它', '那儿', '这儿', '那里', '这里', '该')
# Topic entities come from the noun groups; action/state groups (booking,
# opening, capacity, fee...) name predicates, never the subject of a pronoun.
ACTION_GROUP_IDS = {'booking', 'checkout', 'opening', 'closing', 'capacity', 'fee'}
# A fee or deposit question may carry a transactional action into the query.
FEE_MARKERS = ('收费', '手续费', '费用', '价格')
DEMONSTRATIVES = ('那', '这')
TRANSACTIONAL = ('挂失', '预约', '预订', '借阅')
STOPWORDS = {'怎么', '如何', '什么', '多少', '几点', '可以', '能', '要', '的', '吗', '呢', '有', '在'}


def load_vocabulary(path: Path = SYNONYMS_PATH) -> Dict[str, List[str]]:
    """Read the configurable synonym table (list of {id, terms} groups)."""
    data = yaml.safe_load(path.read_text(encoding='utf-8'))
    vocabulary: Dict[str, List[str]] = {}
    for group in data.get('groups') or []:
        terms = [str(term) for term in group.get('terms') or []]
        for term in terms:
            vocabulary[term] = [other for other in terms if other != term]
    return vocabulary


def topic_terms(vocabulary: Dict[str, List[str]], path: Path = SYNONYMS_PATH) -> List[str]:
    """Terms of the noun groups only: the possible subjects of a pronoun."""
    data = yaml.safe_load(path.read_text(encoding='utf-8'))
    terms: List[str] = []
    for group in data.get('groups') or []:
        if str(group.get('id', '')) in ACTION_GROUP_IDS:
            continue
        terms.extend(str(term) for term in group.get('terms') or [])
    return terms


def _entities(terms: Sequence[str]) -> List[str]:
    # Deterministic: longest first, ties broken by the term itself.  A bare
    # key=len would inherit set iteration order, which varies per process.
    return sorted(set(terms), key=lambda term: (-len(term), term))


def find_entity(text: str, entities: Sequence[str]) -> str | None:
    """Longest vocabulary entity mentioned in the text."""
    for entity in entities:
        if entity in text:
            return entity
    return None


def topic_entity(history: Sequence[Dict], entities: Sequence[str]) -> str | None:
    """Subject of the most recent user turn, else of any turn.

    The subject is normally introduced by the user; assistant turns mention
    other entities (places, tools) that must not capture a pronoun.
    """
    turns = list(history)
    for pool in ([t for t in turns if str(t.get('role', '')) == 'user'], turns):
        for turn in reversed(pool):
            entity = find_entity(str(turn.get('text', '')), entities)
            if entity:
                return entity
    return None


def rewrite_offline(question: str, history: Sequence[Dict] | None = None) -> Dict:
    """Produce a standalone question and keywords with rules only."""
    vocabulary = load_vocabulary()
    subjects = _entities(topic_terms(vocabulary))
    history = list(history or [])
    standalone = question
    topic = topic_entity(history, subjects) if history else None
    if topic:
        for pronoun in PRONOUNS:
            if pronoun in standalone:
                standalone = standalone.replace(pronoun, topic, 1)
                # '那儿' -> '多功能厅' still needs the demonstrative dropped:
                # '那多功能厅几点关门' is not a standalone query.
                for prefix in DEMONSTRATIVES:
                    if standalone.startswith(prefix + topic) and prefix:
                        standalone = standalone[len(prefix):]
                        break
                break
        if any(marker in question for marker in FEE_MARKERS):
            # A fee question usually asks about the action named in the topic
            # turn, not about the entity itself (挂失收费，不是会员卡收费).
            recent = ' '.join(str(turn.get('text', '')) for turn in history[-2:])
            chosen = topic
            for action in TRANSACTIONAL:
                if action in recent and action not in standalone:
                    chosen = topic + action
                    break
            standalone = standalone.replace(topic, chosen, 1)
    keywords = []
    for term in _entities(list(vocabulary)):
        if term in standalone and term not in keywords:
            keywords.append(term)
    for chunk in re.findall(r'[\u4e00-\u9fff]{2,}', standalone):
        if chunk in STOPWORDS or chunk in keywords:
            continue
        keywords.append(chunk)
    keywords = keywords[:6]
    return {'standalone_question': standalone, 'keywords': keywords}