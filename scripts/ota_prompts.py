"""国内 OTA 公开询价文本。只取查询所需字段，渠道、授权和解析由 ota.py 处理。"""

KINDS = dict(hotel="酒店", flight="航班", train="火车", ticket="景点门票")


def query_text(q):
    kind, city, date = q["kind"], q["city"], q["date"]
    if kind == "hotel":
        text = f"{city} {q['name']}，{date}入住，{q['checkout']}离店，{q['rooms']}间，{q['adults']}成人。请列具体房型、床型、早餐、退改、含税总价及预订链接。"
    elif kind == "ticket":
        text = (f"{city} {q['name']} {date}成人门票，请分别列单门票、优惠票和联票套餐，注明包含项目、"
                "适用资格、可用日期、预约要求、退改、实付价和预订入口。讲解、接送等单项服务另列。")
    elif kind == "train":
        routes = "仅查中转换乘方案" if q.get("transfer_only") else "请列直达及可行的中转换乘方案"
        text = (f"{date} {q['origin']}到{city}的火车，{routes}。逐段列车次、出发到达站和日期时刻、席别、余票、"
                "每人票价，注明换乘间隔、是否换站、全程时长与合计票价。")
    else:
        text = f"{date} {q['origin']}到{city}的{KINDS[kind]}，请列班次、出发到达站点和时刻、席别或舱位、每人价格与余票。"
    if q.get("bed"):
        text += {"king": "大床房。", "twin": "双床房。", "multi": "多床房。"}[q["bed"]]
    return text + q.get("extra", "")
