import json
import unittest
from pathlib import Path
from guard import plan, RETENTION_SECONDS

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

    def test_abandoned_lease_is_released_on_next_acquire(self):
        r=plan(self.ledger,"acquire",self.req,100)
        again={**self.req,"leaseId":"lease-2"}
        self.assertEqual(plan(r["ledger"],"acquire",again,1000+3599)["state"],"held")
        later=plan(r["ledger"],"acquire",again,1000+3600)
        self.assertEqual(later["state"],"proposed")
        old=next(l for l in later["ledger"]["leases"] if l["leaseId"]=="lease-1")
        self.assertEqual((old["released"],old["releasedBy"]),(True,"expired"))

    def test_hand_written_capital_paths_can_be_released(self):
        req={**self.req,"paths":["AGENT.md"]}
        r=plan(self.ledger,"acquire",req,100)
        r["ledger"]["leases"][-1]["paths"]=["AGENT.md"]
        self.assertEqual(plan(r["ledger"],"release",req,110)["state"],"proposed")

    def test_owner(self):
        r=plan(self.ledger,"acquire",self.req,100)
        self.assertEqual(plan(r["ledger"],"release",{**self.req,"actor":"other"},110)["state"],"unknown")
        self.assertEqual(plan(r["ledger"],"release",self.req,110)["state"],"proposed")

    def test_route(self):
        self.assertEqual(plan(self.ledger,"acquire",{**self.req,"resource":{}},100)["state"],"unknown")

    def test_same_repo_different_branch_and_case_conflicts(self):
        r=plan(self.ledger,"acquire",self.req,100)
        other={"kind":"github","repository":"DELIGHT0517/BRAINWIRE-APP","branch":"other"}
        ledger={**r["ledger"],"routes":{**r["ledger"]["routes"],"other":other}}
        req={**self.req,"topic":"other","resource":other,"leaseId":"lease-2","paths":["GAMES/A/file.js"]}
        self.assertEqual(plan(ledger,"acquire",req,101)["state"],"held")

    def test_distinct_repos_can_run_in_parallel(self):
        r=plan(self.ledger,"acquire",self.req,100)
        other={"kind":"github","repository":"delight0517/other","branch":"main"}
        ledger={**r["ledger"],"routes":{**r["ledger"]["routes"],"other":other}}
        req={**self.req,"topic":"other","resource":other,"leaseId":"lease-2"}
        self.assertEqual(plan(ledger,"acquire",req,101)["state"],"proposed")

    def test_retention_never_deletes_unreleased_or_unknown_age(self):
        now=RETENTION_SECONDS*2
        old={"released":True,"releasedAt":now-RETENTION_SECONDS}
        recent={"released":True,"releasedAt":now-1}
        unknown={"released":True}
        expired={"released":False,"expiresAt":1,"resource":self.req["resource"],"paths":["unrelated"]}
        ledger={**self.ledger,"leases":[old,recent,unknown,expired]}
        result=plan(ledger,"acquire",self.req,now)
        self.assertEqual(result["state"],"proposed")
        self.assertNotIn(old,result["ledger"]["leases"])
        for lease in (recent,unknown,expired): self.assertIn(lease,result["ledger"]["leases"])

    def test_release_requires_time_and_records_it(self):
        r=plan(self.ledger,"acquire",self.req,100)
        self.assertEqual(plan(r["ledger"],"release",self.req,None)["state"],"unknown")
        released=plan(r["ledger"],"release",self.req,110)
        self.assertEqual(released["lease"]["releasedAt"],110)

if __name__ == "__main__": unittest.main()
