"""Exercise platform query assembly without network, credentials or real trips."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import ota


class QueryPrompts(unittest.TestCase):
    def setUp(self):
        self.query = dict(city="目的城市", date="2027-05-01", private_note="PRIVATE_FIXTURE")

    def test_hotel_criteria_survive_provider_adapters(self):
        q = dict(self.query, kind="hotel", name="示例酒店甲分店", checkout="2027-05-03",
                 rooms=2, adults=3, bed="twin", extra="含早餐可取消")
        with patch.object(ota, "request") as request:
            for provider in ("ctrip", "meituan", "tongcheng"):
                with self.subTest(provider=provider):
                    ota.call(provider, "fixture-auth", q)
                    body = request.call_args.args[1]
                    if provider == "ctrip":
                        text = body["inputs"]["query"]
                    elif provider == "meituan":
                        text = body["query"]
                        self.assertEqual(text, body["originQuery"])
                    else:
                        text = body["extra"]
                    for value in (q["city"], q["name"], q["date"], q["checkout"],
                                  "2间", "3成人", "双床", q["extra"]):
                        self.assertIn(value, text)
                    self.assertNotIn(q["private_note"], text)
                    self.assertNotIn("fixture-auth", text)

    def test_ticket_and_transport_are_distinct(self):
        q = dict(self.query, kind="ticket", name="示例景区")
        ticket = ota.query_text(q)
        for term in ("优惠票", "联票", "适用资格", "实付价", "退改"):
            self.assertIn(term, ticket)
        self.assertEqual(ota.fly_args(q), ["keyword-search", "--query", ticket])
        for value in (q["city"], q["name"], q["date"]):
            self.assertIn(value, ticket)
        for kind in ("flight", "train"):
            text = ota.query_text(dict(self.query, kind=kind, origin="起点城市"))
            for value in ("起点城市", q["city"], q["date"], ota.KINDS[kind]):
                self.assertIn(value, text)
            self.assertNotIn(q["private_note"], text)
            self.assertNotIn(q["name"], text)
            self.assertEqual("换乘间隔" in text, kind == "train")
