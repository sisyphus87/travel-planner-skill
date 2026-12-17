#!/usr/bin/env python3
"""Look up the current 12306 station table. No itinerary or credentials are sent."""
import argparse
from datetime import date, timedelta
import json
from pathlib import Path
import re
from urllib.request import Request, urlopen

SOURCE = "https://www.12306.cn/index/view/infos/sale_time.html"
TABLE = "https://kyfw.12306.cn/otn/index12306/queryAllCacheSaleTime"


def load_table(path=None):
    if path:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    else:
        req = Request(TABLE, data=b"", headers={"Referer": SOURCE})
        with urlopen(req, timeout=18) as response:
            payload = json.load(response)
    if payload.get("status") is not True or not isinstance(payload.get("data"), list):
        raise ValueError("12306 起售表暂不可用，时刻待核")
    return payload["data"]


def sale(rows, station, travel, window=15):
    """Inclusive sale window. An ambiguous entry never becomes a guessed time."""
    if type(window) is not int or not 1 <= window <= 365 or not station.strip():
        raise ValueError("请核对出发站及含乘车日的预售天数")
    use = date.fromisoformat(travel)
    first = use - timedelta(days=window-1)
    times = {str(r.get("sale_time", "")) for r in rows if r.get("station_name") == station and
             str(r.get("start_date", "")) <= first.strftime("%Y%m%d") and
             str(r.get("stop_date", "")) >= use.strftime("%Y%m%d")}
    value = next(iter(times)) if len(times) == 1 else ""
    known = re.fullmatch(r"(?:[01]\d|2[0-3])[0-5]\d", value)
    return {"station": station, "use_date": travel, "date": first.isoformat(),
            "time": value[:2]+":"+value[2:] if known else "", "lead_days": window-1,
            "source": SOURCE, "status": "按现行表推算，临售复核" if known else "起售时刻待核"}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("query", nargs="+", help="出发站=乘车日，精确到站，日期为 YYYY-MM-DD")
    cli.add_argument("--table", type=Path, help="已核对的 12306 JSON 表，用于离线复算")
    cli.add_argument("--window", type=int, default=15, help="含乘车日的现行预售天数")
    args = cli.parse_args()
    try:
        rows = load_table(args.table)
        result = [sale(rows, *q.rsplit("=", 1), window=args.window) for q in args.query]
    except (ValueError, OSError, TypeError, AttributeError) as err:
        cli.error("起售表读取失败或查询格式有误，请在铁路 12306 复核。"+type(err).__name__)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
