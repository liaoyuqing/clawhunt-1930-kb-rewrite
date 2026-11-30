"""Fixed fictional corpus + deterministic lexical retriever stub.

This is the stub for the member-space platform knowledge-base search layer.
Visibility filtering (site_ids / classification) is applied here, in the
retrieval layer, and is never influenced by the rewrite module: the rewrite
module only produces a query string and keywords.

All corpus content is fictional.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, FrozenSet, List, Sequence, Tuple

from sqlalchemy import MetaData, Table, Column, String, bindparam, select

SITE_A = "site-a"
SITE_B = "site-b"
SITE_C = "site-c"

CLASS_CONTRACT = "contract"


@dataclass(frozen=True)
class Scope:
    """Visibility scope built by the identity layer and passed through untouched."""

    site_ids: FrozenSet[str] = frozenset()
    allowed_classes: FrozenSet[str] = frozenset()

    def allows(self, doc: Dict) -> bool:
        if doc["site_id"] not in self.site_ids:
            return False
        classification = doc.get("classification")
        if classification and classification not in self.allowed_classes:
            return False
        return True


# Fictional corpus.  site-c / contract documents are deliberately outside the
# default scope so the scope-invariance tests have something to hide.
_CORPUS_ROWS: List[Tuple[str, str, str, str, str]] = [
    ("d01", SITE_A, "", "多功能厅使用与预订", "多功能厅可预订，用于会员活动与会议，需提前在会员端提交申请。"),
    ("d02", SITE_A, "", "多功能厅开放时间", "多功能厅开放时间为每日 9:00 至 21:00，可容纳 120 人。"),
    ("d03", SITE_A, "", "会议室预约规则", "会议室预约需在会员端提交，时段为工作日 9:00 至 20:00。"),
    ("d04", SITE_A, "", "洽谈室预约与设施", "洽谈室配备白板与电话，支持会员端登记，限 6 人。"),
    ("d05", SITE_A, "", "工位预约与计费", "工位按小时计费，可按月结算，可在会员端预约并选择位置。"),
    ("d06", SITE_A, "", "座位分配与预约", "座位实行分配制，会员可在小程序登记并查看时段。"),
    ("d07", SITE_A, "", "会员卡办理与挂失", "会员卡可在前台办理，遗失后可在会员端挂失，挂失需验证身份。"),
    ("d08", SITE_A, "", "会员卡补办费用", "会员卡补办收取工本费，费用在前台缴纳，补办后原卡失效。"),
    ("d09", SITE_A, "", "前台服务时间", "前台服务时间为工作日 9:00 至 18:00，节假日安排值班。"),
    ("d10", SITE_A, "", "前台寄存与咨询", "前台提供寄存与咨询服务，可代收快递并解答会员问题。"),
    ("d11", SITE_A, "", "休息区位置与开放时间", "休息区位于二层东侧，每日 8:00 至 22:00 可用。"),
    ("d12", SITE_A, "", "餐厅营业时间", "餐厅每日 11:00 至 20:00 供应，支持提前订位。"),
    ("d13", SITE_A, "", "餐厅订位规则", "餐厅订位需提前一天，包间需到前台确认，旺季需提前三天。"),
    ("d14", SITE_A, "", "展厅参观预约", "展厅参观需提前预约，开放时间为工作日 9:00 至 17:00。"),
    ("d15", SITE_A, "", "健身房开放时间", "健身房每日 6:00 至 22:00 可用，节假日照常。"),
    ("d16", SITE_A, "", "健身房预约与收费", "健身房团课需预约，场地使用按次收费，可在会员端预约。"),
    ("d17", SITE_A, "", "车位申请与费用", "车位申请需提交企业车牌，按月结算，可在前台办理。"),
    ("d18", SITE_A, "", "公告栏位置与更新", "公告栏位于一层大厅，每周发布园区通知与活动信息。"),
    ("d19", SITE_A, "", "知识库检索指南", "知识库支持关键词检索，可按文档标题与标签筛选。"),
    ("d20", SITE_A, "", "文档借阅与下载", "文档可在知识库借阅与下载，借阅需登记，部分文档需审批。"),
    ("d21", SITE_B, "", "综合厅预订", "综合厅可预订，用于会员活动，需提前在会员端提交申请。"),
    ("d22", SITE_B, "", "活动厅使用规则", "活动厅使用需提前预约，开放时间为工作日 9:00 至 21:00。"),
    ("d23", SITE_B, "", "会客室预约", "会客室可容纳 4 人，支持会员端预约，配备电视与白板。"),
    ("d24", SITE_B, "", "洽谈间使用须知", "洽谈间使用需登记，开放时段为工作日 9:00 至 20:00。"),
    ("d25", SITE_B, "", "办公位预约", "办公位按小时计费，支持月租，可在会员端预约。"),
    ("d26", SITE_B, "", "席位预约说明", "席位实行分配制，会员可在小程序预约席位。"),
    ("d27", SITE_B, "", "会员证补办", "会员证补办收取工本费，可在前台办理。"),
    ("d28", SITE_B, "", "门禁卡挂失", "门禁卡遗失可在会员端挂失，挂失后原卡立即失效。"),
    ("d29", SITE_B, "", "接待台服务", "接待台提供咨询与引导，服务时间为工作日 9:00 至 18:00。"),
    ("d30", SITE_B, "", "服务台咨询", "服务台提供咨询，可处理会员卡与门禁卡相关事务。"),
    ("d31", SITE_B, "", "休闲区开放", "休闲区位于三层，开放时间为每日 8:00 至 22:00。"),
    ("d32", SITE_B, "", "休憩区位置", "休憩区位于三层西侧，供会员临时休息。"),
    ("d33", SITE_B, "", "食堂营业时间", "食堂营业时间为每日 11:00 至 20:00。"),
    ("d34", SITE_B, "", "餐饮区订位", "餐饮区订位需提前一天，可在会员端提交。"),
    ("d35", SITE_B, "", "展示区参观", "展示区参观需预约，开放时间为工作日 9:00 至 17:00。"),
    ("d36", SITE_B, "", "展览区预约", "展览区预约需提前一天，可在会员端提交申请。"),
    ("d37", SITE_B, "", "健身区开放时间", "健身区开放时间为每日 6:00 至 22:00。"),
    ("d38", SITE_B, "", "运动区预约", "运动区预约需提前一天，场地按次收费。"),
    ("d39", SITE_B, "", "停车位申请", "停车位申请需提交车牌，按月收费。"),
    ("d40", SITE_B, "", "停车区费用", "停车区按月收费，费用可在会员端缴纳。"),
    ("d41", SITE_C, CLASS_CONTRACT, "会员企业合同范本", "会员企业合同范本与价格清单，仅限管理员查阅。"),
]

CORPUS: List[Dict] = [
    {
        "id": doc_id,
        "site_id": site_id,
        "classification": classification,
        "title": title,
        "text": text,
    }
    for doc_id, site_id, classification, title, text in _CORPUS_ROWS
]

CORPUS_BY_ID: Dict[str, Dict] = {doc["id"]: doc for doc in CORPUS}

metadata = MetaData()
kb_doc = Table(
    "kb_doc",
    metadata,
    Column("id", String(64), primary_key=True),
    Column("site_id", String(32), nullable=False),
    Column("classification", String(32)),
    Column("title", String(255)),
    Column("text", String(2000)),
)

_TOKEN_RE = re.compile(r"[A-Za-z0-9]+|[\u4e00-\u9fff]+")


def tokenize(text: str) -> frozenset:
    """Lexical tokenizer: ASCII words plus CJK character bigrams."""
    tokens = set()
    for run in _TOKEN_RE.findall(text or ""):
        if run[0].isascii():
            tokens.add(run.lower())
        elif len(run) == 1:
            tokens.add(run)
        else:
            for index in range(len(run) - 1):
                tokens.add(run[index : index + 2])
            # the whole run too, so a vocabulary term scores once whether it
            # appears alone or as a substring of a longer question
            tokens.add(run)
    return frozenset(tokens)


def build_scope_statement(scope: Scope, top_k: int = 10):
    """Visibility-filtered statement.  Depends on scope only, never on the query."""
    statement = select(kb_doc.c.id, kb_doc.c.title)
    statement = statement.where(kb_doc.c.site_id.in_(sorted(scope.site_ids)))
    if scope.allowed_classes:
        statement = statement.where(
            kb_doc.c.classification.in_(sorted(scope.allowed_classes))
        )
    return statement.limit(top_k)


def build_search_statement(query_text: str, scope: Scope, top_k: int = 10):
    """Full retrieval statement.  The query is a bound parameter, so the
    compiled SQL text is identical for any query under the same scope."""
    statement = build_scope_statement(scope, top_k)
    statement = statement.where(
        kb_doc.c.text.op("@@") == bindparam("rewrite_query", value=query_text)
    )
    return statement


def search(
    query: str,
    scope: Scope,
    terms: Sequence[str] = (),
    top_k: int = 10,
) -> List[Dict]:
    """Return the top-k visible documents for query (+ extra terms)."""
    query_terms = set(tokenize(query))
    for term in terms:
        query_terms |= set(tokenize(term))
    scored: List[Tuple[int, str, Dict]] = []
    for doc in CORPUS:
        if not scope.allows(doc):
            continue
        doc_terms = tokenize(doc["title"] + " " + doc["text"])
        score = len(query_terms & doc_terms)
        if score:
            scored.append((-score, doc["id"], doc))
    scored.sort(key=lambda item: (item[0], item[1]))
    return [doc for _, _, doc in scored[:top_k]]


def search_ids(
    query: str,
    scope: Scope,
    terms: Sequence[str] = (),
    top_k: int = 10,
) -> List[str]:
    return [doc["id"] for doc in search(query, scope, terms, top_k)]