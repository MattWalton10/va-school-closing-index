import os, sys, unittest
from datetime import date
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import trend as t

class Trend(unittest.TestCase):
    def test_roundtrip_and_prune(self):
        tr = t.empty()
        mk = lambda gen, i: {"generated": gen, "days": [{"date": "2026-12-08"}, {"date": "2026-12-01"}],
                             "index": {"51001": [{"i": i, "d": 1}, {"i": 2, "d": 0}]}}
        self.assertTrue(t.add_run(tr, mk("2026-12-06T05:50-05:00", 3)))
        self.assertFalse(t.add_run(tr, mk("2026-12-06T05:50-05:00", 3)))   # same run twice
        t.add_run(tr, mk("2026-12-06T13:50-05:00", 10))
        tr = t.prune(tr, date(2026, 12, 6))
        self.assertNotIn("2026-12-01", tr["f"]["51001"])                      # past day dropped
        cell = t.encode(tr["f"]["51001"]["2026-12-08"])
        self.assertEqual(cell, {"s": 0, "i": "3a", "d": "11"})
        self.assertEqual(t.decode(cell), [[0, 3, 1], [1, 10, 1]])

    def test_sample_runs_ignored(self):
        tr = t.empty()
        self.assertFalse(t.add_run(tr, {"generated": "x", "sample": True}))

if __name__ == "__main__":
    unittest.main()
