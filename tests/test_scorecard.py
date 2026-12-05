import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import scorecard as s

def run(day, lead_day, idx):
    return {"generated": f"{lead_day}T20:17-05:00", "sample": False,
            "days": [{"date": day, "weekend": False}], "index": {f: [{"i": i, "d": 0, "off": False}] for f, i in idx.items()}}

class Card(unittest.TestCase):
    def test_grades_storm_day(self):
        fc = s.record_forecast(run("2027-01-12", "2027-01-11", {"A": 8, "B": 2, "C": 9}), {})
        self.assertEqual(fc["2027-01-12"]["1"]["A"], [8, 0])
        st = {"today": "2027-01-12", "read": ["A", "B", "C"],
              "reports": {"A": [{"date": "2027-01-12", "status": "closed"}], "B": [{"date": "2027-01-12", "status": "closed"}]}}
        oc = s.record_outcomes(st, [], {})
        self.assertEqual(oc["2027-01-12"], {"A": "closed", "B": "closed", "C": "open"})
        r = s.build_report(fc, oc, "2027-01-13")
        self.assertEqual((r["said7"], r["closed7"], r["closings"], r["caught"]), (2, 1, 2, 1))
        self.assertEqual([m["name"] for m in r["missed"]], ["B"])
        self.assertEqual(len(r["storm_days"]), 1)

    def test_quiet_day_not_graded_and_hand_entry_wins(self):
        fc = s.record_forecast(run("2027-01-14", "2027-01-13", {"A": 1}), {})
        oc = s.record_outcomes(None, [{"date": "2027-01-14", "fips": "A", "status": "open"}], {})
        self.assertEqual(oc["2027-01-14"]["A"], "open")
        self.assertEqual(s.build_report(fc, oc, "2027-01-20")["storm_days"], [])

    def test_closing_seen_earlier_is_kept(self):
        st = {"today": "2027-01-12", "read": ["A"], "reports": {"A": [{"date": "2027-01-12", "status": "closed"}]}}
        oc = s.record_outcomes(st, [], {})
        oc = s.record_outcomes({"today": "2027-01-12", "read": ["A"], "reports": {}}, [], oc)
        self.assertEqual(oc["2027-01-12"]["A"], "closed")

if __name__ == "__main__":
    unittest.main()
