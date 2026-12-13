"""Public research prompts sent only to the Xiaohongshu Diandian chat."""

TEMPLATES = {
    "food": (
        "请广泛检索当地食客的实访笔记，按街区、具体分店合并同一餐厅，初选最多五家。"
        "区分本地特色与游客打卡，列出招牌菜、人均区间、排队时段和适合谁。"
        "降低探店合作、团购导流、同文案多账号、无实吃细节的推广内容的权重。"
        "比起正文夸赞和点赞量，更重视不同食客在评论区反复提到的口味、卫生、分量、"
        "服务、价格变化与更好替代，分别说明一致意见、反例与分店混淆。"
    ),
    "transit": (
        "请检索实际乘车记录，按方向区分直通车、旅游专线、县际班车与拼车。"
        "归纳站点别称、具体上车位置、换乘、实际耗时、返程末班线索和错过后的备选。"
        "区分工作日、节假日和季节变化，优先列出乘客评论对站点迁移、停运、临时改点的纠正。"
        "排除揽客广告和私人联系方式。班次与票价仅作线索，列出待向运营方确认的事项。"
    ),
    "area": (
        "请广泛比较独立实游笔记，按片区归纳顺路的组合、游览时段、步行强度、"
        "排队、施工和可舍弃的安排。辨别重复推广与实访，优先列出评论中对热门建议的"
        "反例、季节差异和实际可行的替代方案。"
    ),
}
EVIDENCE = (
    "按来源去重，区分笔记正文、读者评论与推断。给出可回查的原帖标题或链接、"
    "实访或发布日期。未看到评论、来源不足或说法冲突请明确标出，不编造评论、链接或检索量。"
)


def make_question(scene, params):
    if scene not in TEMPLATES or set(params) != {"topic"}:
        raise ValueError("research food|transit|area expects only a public topic")
    topic = params["topic"]
    if not isinstance(topic, str) or not 1 <= len(topic.strip()) <= 240:
        raise ValueError("expected a public travel topic of 1–240 characters")
    return "研究主题：" + topic.strip() + "。 " + TEMPLATES[scene] + EVIDENCE
