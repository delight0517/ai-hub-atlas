import json
import unittest
from pathlib import Path
from guard import plan

class GuardTest(unittest.TestCase):
    def setUp(self):
        self.ledger=json.loads(Path(__file__).with_name("ledger.json").read_text())
        self.req=dict(topic="brainwire",device="chatgpt",task="fix",actor="user-1",
                      leaseId="lease-1",baseRevision="a"*40,paths=["games/a"],
                      resource=self.ledger["routes"]["brainwire"])

    def test_collision(self):
        r=plan(self.ledger,"acquire",self.req,100)
        self.assertEqual(r["state"],"proposed")
        self.assertEqual(plan(r["ledger"],"acquire",{**self.req,"device":"claude",
                         "leaseId":"lease-2","paths":["games"]},101)["state"],"held")

    def test_no_expired_automatic_takeover(self):
        r=plan(self.ledger,"acquire",self.req,100)
        self.assertEqual(plan(r["ledger"],"check",self.req,2000)["state"],"unknown")
        self.assertEqual(plan(r["ledger"],"acquire",{**self.req,"leaseId":"lease-2"},2000)["state"],"held")

    def test_owner(self):
        r=plan(self.ledger,"acquire",self.req,100)
        self.assertEqual(plan(r["ledger"],"release",{**self.req,"actor":"other"},110)["state"],"unknown")
        self.assertEqual(plan(r["ledger"],"release",self.req,110)["state"],"proposed")

    def test_route(self):
        self.assertEqual(plan(self.ledger,"acquire",{**self.req,"resource":{}},100)["state"],"unknown")

if __name__ == "__main__": unittest.main()
