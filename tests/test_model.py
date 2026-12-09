import os, sys, unittest
from datetime import date, datetime, timedelta
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import update_index as u

def series(snow_per_hour, temp, start, hours=24 * 6):
    return {u.hour_key(start + timedelta(hours=k)): (snow_per_hour if 30 <= k < 42 else 0.0, 0.0, temp)
            for k in range(hours)}

class Model(unittest.TestCase):
    def test_chance_rises_with_snow(self):
        ps = [u.p_close(s, 1.5, 1) for s in (0, 0.5, 1.5, 4, 10)]
        self.assertEqual(ps[0], 0)
        self.assertTrue(all(a < b for a, b in zip(ps, ps[1:])))
        self.assertAlmostEqual(u.p_close(1.5, 1.5, 0), 0.5, delta=0.08)

    def test_score_delay_and_calendar(self):
        now = datetime(2026, 12, 7, 5, 50, tzinfo=u.TZ)
        start = datetime(2026, 12, 6, 0, tzinfo=u.TZ)
        loc = {"t50": 2.0}
        src = {"a": series(0.25, 28, start)}       # 3" of snow Dec 7, 6 AM-6 PM
        days = [date(2026, 12, 7), date(2026, 12, 8)]
        out = u.score(loc, src, days, now, {"days_off": ["2026-12-07"]})
        self.assertTrue(out[0]["off"]); self.assertFalse(out[1]["off"])
        self.assertGreaterEqual(out[1]["i"], 5)
        for x in out:
            self.assertLessEqual(x["p"] + x["dp"], 1.0001)
            self.assertTrue(0 <= x["i"] <= 10 and 0 <= x["d"] <= 10)

    def test_wssi_blend(self):
        sq = [[(0, 0), (2, 0), (2, 2), (0, 2), (0, 0)]]
        self.assertTrue(u.point_in_rings(1, 1, sq)); self.assertFalse(u.point_in_rings(3, 1, sq))
        self.assertEqual(u.wssi_chances([0, 0, 0, 0, 0]), (0.0, 0.0))
        pc, _ = u.wssi_chances([1, 1, 1, 0.5, 0])
        self.assertGreater(pc, 0.8)
        now = datetime(2026, 12, 7, 5, 50, tzinfo=u.TZ)
        start = datetime(2026, 12, 6, 0, tzinfo=u.TZ)
        src = {"a": series(0.0, 40, start)}            # models: nothing
        days = [date(2026, 12, 8)]
        calm = u.score({"t50": 2.0}, src, days, now)[0]
        stormy = u.score({"t50": 2.0}, src, days, now, None, {"2026-12-08": [1, 1, 0.9, 0.6, 0.1]})[0]
        self.assertEqual(calm["i"], 0)
        self.assertGreater(stormy["i"], calm["i"]); self.assertEqual(stormy["n"], 2)
        self.assertEqual(stormy["w"][1], 100); self.assertEqual(stormy["snow"], 0)

    def test_ecmwf_ensemble(self):
        now = datetime(2026, 12, 7, 5, 50, tzinfo=u.TZ)
        start = datetime(2026, 12, 6, 0, tzinfo=u.TZ)
        days = [date(2026, 12, 8)]
        calm = {"a": series(0.0, 40, start)}
        half = [series(0.5, 28, start)] * 25 + [series(0.0, 40, start)] * 26   # 25 of 51 runs snowy
        both = u.score({"t50": 2.0}, dict(calm, ecmwf_ens=half), days, now)[0]
        self.assertEqual(both["n"], 2)
        self.assertGreater(both["i"], 0)
        allsnow = u.score({"t50": 2.0}, dict(calm, ecmwf_ens=[series(0.5, 28, start)] * 51), days, now)[0]
        self.assertGreater(allsnow["p"], both["p"])

    def test_ens_cache_round_trip(self):
        import tempfile
        now = datetime(2026, 12, 7, 5, 0, tzinfo=u.TZ)
        old = u.ENS_CACHE
        u.ENS_CACHE = os.path.join(tempfile.mkdtemp(), "c.json.gz")
        try:
            ens = {"51001": [{"2026-12-07T05": (0.5, 0.0, 30.0)}]}
            u.save_ens_cache(ens, now)
            self.assertEqual(u.load_ens_cache(now + timedelta(hours=6)), ens)
            self.assertIsNone(u.load_ens_cache(now + timedelta(hours=10)))
        finally:
            u.ENS_CACHE = old

    def test_depth_and_refreeze(self):
        start = datetime(2026, 12, 4, 0, tzinfo=u.TZ)
        day = date(2026, 12, 8)
        def build(depth, high, low):
            ser = {}
            for k in range(24 * 6):
                t = start + timedelta(hours=k)
                snow = 0.5 if 24 <= k < 36 else 0.0                 # 6" on Dec 5, then dry
                temp = high if t.hour in (13, 14, 15) else (low if t.hour < 8 else 30)
                ser[u.hour_key(t)] = (snow, 0.0, temp, depth)
            return ser
        # cold, 3 days later; snow cleared off (no depth) -> almost nothing left
        gone = u.effective_for_day(build(0.0, 30, 25), day)[2]
        stays = u.effective_for_day(build(5.0, 30, 25), day)[2]
        self.assertLess(gone, 0.05); self.assertGreater(stays, gone)
        # melting by day, hard freeze overnight -> refreeze adds to the morning
        melt = u.effective_for_day(build(4.0, 40, 24), day)[2]
        nomelt = u.effective_for_day(build(4.0, 33, 24), day)[2]
        self.assertGreater(melt, nomelt)

    def test_no_data_is_none(self):
        now = datetime(2026, 12, 7, 5, tzinfo=u.TZ)
        self.assertEqual(u.score({"t50": 1}, {}, [date(2026, 12, 7)], now), [None])

if __name__ == "__main__":
    unittest.main()
