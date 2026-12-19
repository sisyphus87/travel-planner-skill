"""Public research prompts sent only to the Xiaohongshu Diandian chat."""

TEMPLATES = {
    "route": (
        "用相同天数、季节、进出点和交通方式比较候选路线，优先找实际走完或中途删站的记录。"
        "逐线列出最难替代的体验、转场占用、连续早起和换宿负担、舍弃项。"
        "找出看似顺路却容易赶不上的一段，给出删一站后的得失。区分自驾、跟团和自由行。"
    ),
    "stay": (
        "按早晚目的地比较住区，核对夜归、早班接驳、拖箱路面、坡度与可下车的位置。"
        "如有具体酒店，按准确分店归纳隔音、卫生、施工和临时换房等反复反馈，区分楼层、房型和整改前后。"
        "将片区问题与单店问题分开，排除揽客和置换推广，不推断入住认证、房价或库存。"
    ),
    "sight": (
        "按实际到访顺序还原从抵达到离场的过程，比较入口、预约核验、排队、园内交通和返程瓶颈。"
        "拆分等待与净游览时间，区分普通日和高峰日。找出常见走错点、可跳过的付费项目与省时走法。"
        "标明票种、预约和开放规则中需向景区复核的部分。"
    ),
    "season": (
        "按实访年月、具体位置与时段对照同季实拍和扑空记录，区分往年经验与本季现场观察。"
        "分析花期、水位、能见度或假日客流中真正影响本次选择的因素，给出改时间或换点的判断依据。"
        "不要把发帖日当实访日，或用往年个案预测今年的天气、景观和客流。"
    ),
    "access": (
        "按实际步行路线拆解从下车点到入口、核心区域及出口的负担，指出台阶、长坡、绕行、休息点与卫生间。"
        "根据给定的通行需求比较省力路线、接驳与提前退出方案。区分推车、轮椅、拖箱和徒步体验，"
        "未证实的无障碍设施或开放状态请标明待核。"
    ),
    "drive": (
        "按行驶方向和出发时段查自驾实走记录，比较导航耗时与实际耗时，找出堵点、限行线索和绕行代价。"
        "核对停车场入口、满位时的替代、停车后步行或接驳成本。区分正常路况与施工、节假日或恶劣天气个案。"
        "通行限制、路况和安全要求留待交管或运营方核实。"
    ),
    "backup": (
        "针对给定的受阻原因、所在片区、剩余时间和下一固定节点，找实际有人走成功的替代方案。"
        "比较切换时机、绕行、预约门槛和最迟离开时间，剔除会受同一问题影响的备选。"
        "若证据不足，说明哪一段无法确认，保留取消或直接返程选项。"
    ),
    "city_food": (
        "请从全城独立食客的实吃笔记里整理一份地方风味指南，不限景点、住处、沿线距离或餐次。"
        "先按食物合并俗名和别称，区分本地特色和通用网红餐。找早市小吃、家常菜、夜宵、饮品和应季鲜果，"
        "包括没有固定门店的摊食和食材。每种给出具体口感、怎么点或挑、什么时节或场合适合、常见踩坑。"
        "有多家可信候选时并列完整分店名和街区，比较做法、招牌、价格或排队差异，缺证据就只保留食物。"
        "另挑能一次看懂多种风味的城市美食攻略原帖，给出完整标题和最有用的细节。"
        "优先参考点单记录和评论纠错，标出合作推广、搬运、分店混淆和停业线索。"
    ),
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
FOLLOWUP = (
    "请只查这个疑点，找独立实访记录和评论中的反例或纠错，优先补充不同来源。"
    "检查差异能否由时间、位置或适用条件解释。给出可定位原帖的标题、别称或关键词，"
    "查不到新增证据就说明缺口，不复述整份攻略。"
)
EVIDENCE = (
    "合并转载和重复推广，区分笔记正文、读者评论与推断。每项关键判断附可回查的原帖标题或链接，"
    "分别注明实访和发布日期。未看到评论、日期不明、来源不足或说法冲突请明确标出，不编造评论、链接或检索量。"
)


def _public_text(value, field, limit):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= limit:
        raise ValueError(f"expected a public {field} of 1–{limit} characters")
    text = value.strip()
    return text if text.endswith(("。", "？", "！", "?", "!", ".")) else text + "。"


def make_question(scene, params):
    """One independent Diandian question. Never fetch or retain a previous turn."""
    if scene not in TEMPLATES and scene != "followup":
        raise ValueError("unknown research scene: choose " + "|".join((*TEMPLATES, "followup")))
    fields = {"topic", "clue", "gap"} if scene == "followup" else {"topic"}
    if not isinstance(params, dict) or set(params) != fields:
        raise ValueError(f"research {scene} expects only " + ", ".join(sorted(fields)))
    topic = _public_text(params["topic"], "topic", 240)
    if scene == "followup":
        clue = _public_text(params["clue"], "clue", 160)
        gap = _public_text(params["gap"], "gap", 160)
        prompt = f"待核实的公开线索（可能有误）：{clue}本次疑点：{gap}{FOLLOWUP}"
    else:
        prompt = TEMPLATES[scene]
    question = f"研究主题：{topic}{prompt}{EVIDENCE}"
    if len(question) > 1000:  # MCP counts Unicode code points.
        raise ValueError("Diandian question exceeds 1000 characters")
    return question
