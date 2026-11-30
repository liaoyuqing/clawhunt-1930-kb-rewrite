# 改写 vs 不改写 检索召回率@10 对比报告

- 对比口径：30 组虚构多轮样例，top_k = 10，四种互不相同的确定性检索实现
- 实现一：词元重叠计数；实现二：带语料 IDF 的 BM25；实现三：哈希桶向量余弦（软匹配，部分重叠即得分）；实现四：字符二元余弦，不走 tokenize()
- 评分引擎在交付模块 api/app/kb/compare.py：语料、scope、相关性判据、改写臂全部注入
- 各实现都只从语料文本与查询词打分，不接收标注的相关文档；相关文档只用于计算命中
- 改写臂：静态 ground truth。standalone_question 与 6 个 keywords 逐字读自
  tests/fixtures/rewrite/expected/sNN.expected.json（一次录制、此后只读），
  测试期不调用任何规则或模型现场生成期望值；同义词扩展按 synonyms.yaml
- 不改写臂：原始问题（无关键词扩展）
- 可见范围：同一 Scope 对象用于两臂，改写不改变过滤条件
- 无标签泄漏：对比与打分只把冻结记录当作被测输入透传给检索器；相关文档只用于
  计算命中，从不参与构造查询

## 汇总

| 检索实现 | 不改写命中 | 仅补全命中 | 补全+同义命中 | 不改写召回率 | 改写召回率 | 不低于 |
| --- | --- | --- | --- | --- | --- | --- |
| bm25 | 10 / 30 | 22 / 30 | 30 / 30 | 0.3333 | 1.0 | 30 / 30 |
| chargram | 15 / 30 | 23 / 30 | 30 / 30 | 0.5 | 1.0 | 30 / 30 |
| hashvec | 20 / 30 | 26 / 30 | 30 / 30 | 0.6667 | 1.0 | 30 / 30 |
| overlap | 10 / 30 | 22 / 30 | 30 / 30 | 0.3333 | 1.0 | 30 / 30 |

### 分类别（每类含全部检索实现）

| 类别 | 记录数 | 不改写命中 | 改写命中 | 不改写召回率@10 | 改写召回率@10 | 有差异的记录 |
| --- | --- | --- | --- | --- | --- | --- |
| coreference | 60 | 22 | 60 | 0.3667 | 1.0 | 38 / 60 |
| no_change | 20 | 20 | 20 | 1.0 | 1.0 | 0 / 20 |
| synonym | 40 | 13 | 40 | 0.325 | 1.0 | 27 / 40 |

- 改写未改变结果的记录（两臂判分相同，基础情形因此被抓进分母）：55 / 120；这些记录同样计入「不低于」判定，未被排除

- 阴性对照（改写输入=原问题、无扩展词）：120 / 120 组两臂排名完全相同、对照臂召回 55/120（= 不改写基线 55/120），通过
- 错实体对照（把先行语解析成另一无共现实体、查询仍通顺）：召回 36/60，低于正确改写臂 60/60；若改写只是注入关键词，该臂不会变差，通过
- 仅冻结关键词对照（同一冻结问题，只用记录里的 6 个关键词、不加同义词）：召回 119/120，不改写 55/120；与交付臂的差额即同义扩展的贡献，仅作交叉核对
- 增益来源：改写为查询新增的词元合计 302 个（逐组见 CSV 的 added_terms 列）；纯指代问题（如「那它几点关门」）不含任何实体，未改写时无法命中

- 明细行数：120（30 组样例 × 4 种检索实现）
- 改写后召回率@10 不低于不改写的记录数：120 / 120
- 结论：达标

## 逐组明细

| 样例 | 类别 | 检索实现 | 原始问题 | 改写后问题 | 相关文档 | 不改写@10 | 改写@10 | 达标 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| s01 | coreference | overlap | 那它几点关门 | 多功能厅几点关门 | d02 | 0 | 1 | 是 |
| s01 | coreference | bm25 | 那它几点关门 | 多功能厅几点关门 | d02 | 0 | 1 | 是 |
| s01 | coreference | hashvec | 那它几点关门 | 多功能厅几点关门 | d02 | 0 | 1 | 是 |
| s01 | coreference | chargram | 那它几点关门 | 多功能厅几点关门 | d02 | 1 | 1 | 是 |
| s02 | coreference | overlap | 这个要提前多久 | 会议室要提前多久 | d03 | 0 | 1 | 是 |
| s02 | coreference | bm25 | 这个要提前多久 | 会议室要提前多久 | d03 | 0 | 1 | 是 |
| s02 | coreference | hashvec | 这个要提前多久 | 会议室要提前多久 | d03 | 0 | 1 | 是 |
| s02 | coreference | chargram | 这个要提前多久 | 会议室要提前多久 | d03 | 0 | 1 | 是 |
| s03 | coreference | overlap | 那儿有投影吗 | 洽谈室有投影吗 | d04 | 0 | 1 | 是 |
| s03 | coreference | bm25 | 那儿有投影吗 | 洽谈室有投影吗 | d04 | 0 | 1 | 是 |
| s03 | coreference | hashvec | 那儿有投影吗 | 洽谈室有投影吗 | d04 | 0 | 1 | 是 |
| s03 | coreference | chargram | 那儿有投影吗 | 洽谈室有投影吗 | d04 | 0 | 1 | 是 |
| s04 | coreference | overlap | 它支持月租吗 | 工位支持月租吗 | d05 | 0 | 1 | 是 |
| s04 | coreference | bm25 | 它支持月租吗 | 工位支持月租吗 | d05 | 0 | 1 | 是 |
| s04 | coreference | hashvec | 它支持月租吗 | 工位支持月租吗 | d05 | 1 | 1 | 是 |
| s04 | coreference | chargram | 它支持月租吗 | 工位支持月租吗 | d05 | 1 | 1 | 是 |
| s05 | coreference | overlap | 这个要押金吗 | 座位要押金吗 | d06 | 0 | 1 | 是 |
| s05 | coreference | bm25 | 这个要押金吗 | 座位要押金吗 | d06 | 0 | 1 | 是 |
| s05 | coreference | hashvec | 这个要押金吗 | 座位要押金吗 | d06 | 1 | 1 | 是 |
| s05 | coreference | chargram | 这个要押金吗 | 座位要押金吗 | d06 | 1 | 1 | 是 |
| s06 | coreference | overlap | 它要收手续费吗 | 会员卡挂失要收手续费吗 | d07 | 0 | 1 | 是 |
| s06 | coreference | bm25 | 它要收手续费吗 | 会员卡挂失要收手续费吗 | d07 | 0 | 1 | 是 |
| s06 | coreference | hashvec | 它要收手续费吗 | 会员卡挂失要收手续费吗 | d07 | 0 | 1 | 是 |
| s06 | coreference | chargram | 它要收手续费吗 | 会员卡挂失要收手续费吗 | d07 | 0 | 1 | 是 |
| s07 | coreference | overlap | 那儿周末有人吗 | 前台周末有人吗 | d09 | 0 | 1 | 是 |
| s07 | coreference | bm25 | 那儿周末有人吗 | 前台周末有人吗 | d09 | 0 | 1 | 是 |
| s07 | coreference | hashvec | 那儿周末有人吗 | 前台周末有人吗 | d09 | 1 | 1 | 是 |
| s07 | coreference | chargram | 那儿周末有人吗 | 前台周末有人吗 | d09 | 0 | 1 | 是 |
| s08 | coreference | overlap | 它几点开放 | 休息区几点开放 | d11 | 1 | 1 | 是 |
| s08 | coreference | bm25 | 它几点开放 | 休息区几点开放 | d11 | 1 | 1 | 是 |
| s08 | coreference | hashvec | 它几点开放 | 休息区几点开放 | d11 | 1 | 1 | 是 |
| s08 | coreference | chargram | 它几点开放 | 休息区几点开放 | d11 | 1 | 1 | 是 |
| s09 | coreference | overlap | 它营业到几点 | 餐厅营业到几点 | d12 | 1 | 1 | 是 |
| s09 | coreference | bm25 | 它营业到几点 | 餐厅营业到几点 | d12 | 1 | 1 | 是 |
| s09 | coreference | hashvec | 它营业到几点 | 餐厅营业到几点 | d12 | 1 | 1 | 是 |
| s09 | coreference | chargram | 它营业到几点 | 餐厅营业到几点 | d12 | 1 | 1 | 是 |
| s10 | coreference | overlap | 这个要收费吗 | 展厅预约要收费吗 | d14 | 0 | 1 | 是 |
| s10 | coreference | bm25 | 这个要收费吗 | 展厅预约要收费吗 | d14 | 0 | 1 | 是 |
| s10 | coreference | hashvec | 这个要收费吗 | 展厅预约要收费吗 | d14 | 1 | 1 | 是 |
| s10 | coreference | chargram | 这个要收费吗 | 展厅预约要收费吗 | d14 | 0 | 1 | 是 |
| s11 | coreference | overlap | 它周末开吗 | 健身房周末开吗 | d15 | 0 | 1 | 是 |
| s11 | coreference | bm25 | 它周末开吗 | 健身房周末开吗 | d15 | 0 | 1 | 是 |
| s11 | coreference | hashvec | 它周末开吗 | 健身房周末开吗 | d15 | 1 | 1 | 是 |
| s11 | coreference | chargram | 它周末开吗 | 健身房周末开吗 | d15 | 1 | 1 | 是 |
| s12 | coreference | overlap | 它要收费吗 | 车位要收费吗 | d17 | 0 | 1 | 是 |
| s12 | coreference | bm25 | 它要收费吗 | 车位要收费吗 | d17 | 0 | 1 | 是 |
| s12 | coreference | hashvec | 它要收费吗 | 车位要收费吗 | d17 | 1 | 1 | 是 |
| s12 | coreference | chargram | 它要收费吗 | 车位要收费吗 | d17 | 0 | 1 | 是 |
| s13 | coreference | overlap | 它更新及时吗 | 公告栏更新及时吗 | d18 | 1 | 1 | 是 |
| s13 | coreference | bm25 | 它更新及时吗 | 公告栏更新及时吗 | d18 | 1 | 1 | 是 |
| s13 | coreference | hashvec | 它更新及时吗 | 公告栏更新及时吗 | d18 | 1 | 1 | 是 |
| s13 | coreference | chargram | 它更新及时吗 | 公告栏更新及时吗 | d18 | 1 | 1 | 是 |
| s14 | coreference | overlap | 这个好查吗 | 知识库好查吗 | d19 | 0 | 1 | 是 |
| s14 | coreference | bm25 | 这个好查吗 | 知识库好查吗 | d19 | 0 | 1 | 是 |
| s14 | coreference | hashvec | 这个好查吗 | 知识库好查吗 | d19 | 0 | 1 | 是 |
| s14 | coreference | chargram | 这个好查吗 | 知识库好查吗 | d19 | 0 | 1 | 是 |
| s15 | coreference | overlap | 它要收费吗 | 文档借阅要收费吗 | d20 | 0 | 1 | 是 |
| s15 | coreference | bm25 | 它要收费吗 | 文档借阅要收费吗 | d20 | 0 | 1 | 是 |
| s15 | coreference | hashvec | 它要收费吗 | 文档借阅要收费吗 | d20 | 0 | 1 | 是 |
| s15 | coreference | chargram | 它要收费吗 | 文档借阅要收费吗 | d20 | 0 | 1 | 是 |
| s16 | synonym | overlap | 工位怎么预约 | 工位怎么预约 | d06 | 1 | 1 | 是 |
| s16 | synonym | bm25 | 工位怎么预约 | 工位怎么预约 | d06 | 1 | 1 | 是 |
| s16 | synonym | hashvec | 工位怎么预约 | 工位怎么预约 | d06 | 1 | 1 | 是 |
| s16 | synonym | chargram | 工位怎么预约 | 工位怎么预约 | d06 | 1 | 1 | 是 |
| s17 | synonym | overlap | 会议室的使用规则 | 会议室的使用规则 | d04 | 0 | 1 | 是 |
| s17 | synonym | bm25 | 会议室的使用规则 | 会议室的使用规则 | d04 | 0 | 1 | 是 |
| s17 | synonym | hashvec | 会议室的使用规则 | 会议室的使用规则 | d04 | 0 | 1 | 是 |
| s17 | synonym | chargram | 会议室的使用规则 | 会议室的使用规则 | d04 | 0 | 1 | 是 |
| s18 | synonym | overlap | 座位怎么申请 | 座位怎么申请 | d05 | 0 | 1 | 是 |
| s18 | synonym | bm25 | 座位怎么申请 | 座位怎么申请 | d05 | 0 | 1 | 是 |
| s18 | synonym | hashvec | 座位怎么申请 | 座位怎么申请 | d05 | 1 | 1 | 是 |
| s18 | synonym | chargram | 座位怎么申请 | 座位怎么申请 | d05 | 0 | 1 | 是 |
| s19 | synonym | overlap | 洽谈室怎么预订 | 洽谈室怎么预订 | d03 | 0 | 1 | 是 |
| s19 | synonym | bm25 | 洽谈室怎么预订 | 洽谈室怎么预订 | d03 | 0 | 1 | 是 |
| s19 | synonym | hashvec | 洽谈室怎么预订 | 洽谈室怎么预订 | d03 | 1 | 1 | 是 |
| s19 | synonym | chargram | 洽谈室怎么预订 | 洽谈室怎么预订 | d03 | 0 | 1 | 是 |
| s20 | synonym | overlap | 工位的使用时长 | 工位的使用时长 | d06 | 0 | 1 | 是 |
| s20 | synonym | bm25 | 工位的使用时长 | 工位的使用时长 | d06 | 0 | 1 | 是 |
| s20 | synonym | hashvec | 工位的使用时长 | 工位的使用时长 | d06 | 0 | 1 | 是 |
| s20 | synonym | chargram | 工位的使用时长 | 工位的使用时长 | d06 | 0 | 1 | 是 |
| s21 | synonym | overlap | 会议室可以容纳多少人 | 会议室可以容纳多少人 | d04 | 0 | 1 | 是 |
| s21 | synonym | bm25 | 会议室可以容纳多少人 | 会议室可以容纳多少人 | d04 | 0 | 1 | 是 |
| s21 | synonym | hashvec | 会议室可以容纳多少人 | 会议室可以容纳多少人 | d04 | 1 | 1 | 是 |
| s21 | synonym | chargram | 会议室可以容纳多少人 | 会议室可以容纳多少人 | d04 | 1 | 1 | 是 |
| s22 | synonym | overlap | 座位怎么收费 | 座位怎么收费 | d05 | 0 | 1 | 是 |
| s22 | synonym | bm25 | 座位怎么收费 | 座位怎么收费 | d05 | 0 | 1 | 是 |
| s22 | synonym | hashvec | 座位怎么收费 | 座位怎么收费 | d05 | 0 | 1 | 是 |
| s22 | synonym | chargram | 座位怎么收费 | 座位怎么收费 | d05 | 0 | 1 | 是 |
| s23 | synonym | overlap | 洽谈室几点开放 | 洽谈室几点开放 | d03 | 0 | 1 | 是 |
| s23 | synonym | bm25 | 洽谈室几点开放 | 洽谈室几点开放 | d03 | 0 | 1 | 是 |
| s23 | synonym | hashvec | 洽谈室几点开放 | 洽谈室几点开放 | d03 | 0 | 1 | 是 |
| s23 | synonym | chargram | 洽谈室几点开放 | 洽谈室几点开放 | d03 | 0 | 1 | 是 |
| s24 | synonym | overlap | 工位怎么预订 | 工位怎么预订 | d06 | 0 | 1 | 是 |
| s24 | synonym | bm25 | 工位怎么预订 | 工位怎么预订 | d06 | 0 | 1 | 是 |
| s24 | synonym | hashvec | 工位怎么预订 | 工位怎么预订 | d06 | 1 | 1 | 是 |
| s24 | synonym | chargram | 工位怎么预订 | 工位怎么预订 | d06 | 0 | 1 | 是 |
| s25 | synonym | overlap | 会议室要提前多久预约 | 会议室要提前多久预约 | d04 | 1 | 1 | 是 |
| s25 | synonym | bm25 | 会议室要提前多久预约 | 会议室要提前多久预约 | d04 | 1 | 1 | 是 |
| s25 | synonym | hashvec | 会议室要提前多久预约 | 会议室要提前多久预约 | d04 | 1 | 1 | 是 |
| s25 | synonym | chargram | 会议室要提前多久预约 | 会议室要提前多久预约 | d04 | 1 | 1 | 是 |
| s26 | no_change | overlap | 多功能厅的容量是多少 | 多功能厅的容量是多少 | d02 | 1 | 1 | 是 |
| s26 | no_change | bm25 | 多功能厅的容量是多少 | 多功能厅的容量是多少 | d02 | 1 | 1 | 是 |
| s26 | no_change | hashvec | 多功能厅的容量是多少 | 多功能厅的容量是多少 | d02 | 1 | 1 | 是 |
| s26 | no_change | chargram | 多功能厅的容量是多少 | 多功能厅的容量是多少 | d02 | 1 | 1 | 是 |
| s27 | no_change | overlap | 会员卡怎么挂失 | 会员卡怎么挂失 | d07 | 1 | 1 | 是 |
| s27 | no_change | bm25 | 会员卡怎么挂失 | 会员卡怎么挂失 | d07 | 1 | 1 | 是 |
| s27 | no_change | hashvec | 会员卡怎么挂失 | 会员卡怎么挂失 | d07 | 1 | 1 | 是 |
| s27 | no_change | chargram | 会员卡怎么挂失 | 会员卡怎么挂失 | d07 | 1 | 1 | 是 |
| s28 | no_change | overlap | 餐厅的营业时间 | 餐厅的营业时间 | d12 | 1 | 1 | 是 |
| s28 | no_change | bm25 | 餐厅的营业时间 | 餐厅的营业时间 | d12 | 1 | 1 | 是 |
| s28 | no_change | hashvec | 餐厅的营业时间 | 餐厅的营业时间 | d12 | 1 | 1 | 是 |
| s28 | no_change | chargram | 餐厅的营业时间 | 餐厅的营业时间 | d12 | 1 | 1 | 是 |
| s29 | no_change | overlap | 健身房怎么预约 | 健身房怎么预约 | d16 | 1 | 1 | 是 |
| s29 | no_change | bm25 | 健身房怎么预约 | 健身房怎么预约 | d16 | 1 | 1 | 是 |
| s29 | no_change | hashvec | 健身房怎么预约 | 健身房怎么预约 | d16 | 1 | 1 | 是 |
| s29 | no_change | chargram | 健身房怎么预约 | 健身房怎么预约 | d16 | 1 | 1 | 是 |
| s30 | no_change | overlap | 知识库怎么检索文档 | 知识库怎么检索文档 | d19 | 1 | 1 | 是 |
| s30 | no_change | bm25 | 知识库怎么检索文档 | 知识库怎么检索文档 | d19 | 1 | 1 | 是 |
| s30 | no_change | hashvec | 知识库怎么检索文档 | 知识库怎么检索文档 | d19 | 1 | 1 | 是 |
| s30 | no_change | chargram | 知识库怎么检索文档 | 知识库怎么检索文档 | d19 | 1 | 1 | 是 |
