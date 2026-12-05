import unittest, datetime as dt
import update
class TestSCI(unittest.TestCase):
    def test_probabilities(self):
        for snow in (0,.1,.5,1,2,10,100):
            for ice in (0,1,5):
                c,d=update.member_outcomes(snow,ice,.8)
                self.assertGreaterEqual(c,0); self.assertGreaterEqual(d,0); self.assertLessEqual(c+d,1)
        self.assertEqual(update.member_outcomes(0,0,1),(0,0))
        self.assertGreater(update.member_outcomes(5,0,1)[0],update.member_outcomes(.5,0,1)[0])
    def test_horizon(self):
        self.assertEqual(update.horizon(dt.datetime(2026,12,7,6))[0],dt.date(2026,12,7))
        self.assertEqual(update.horizon(dt.datetime(2026,12,7,14))[0],dt.date(2026,12,8))
    def test_calendar(self):
        loc={'id':'51087'}
        self.assertEqual(update.calendar_status(loc,dt.date(2026,12,21)),'no_school')
        self.assertEqual(update.calendar_status(loc,dt.date(2026,12,7)),'school_day')
        self.assertEqual(update.calendar_status({'id':'99999'},dt.date(2026,12,7)),'calendar_unverified')
    def test_combine(self):
        self.assertEqual(update.combine([[(.6,.2)],[(.8,.1)]],0),(7.0,1.5))
        self.assertEqual(update.combine([[(.6,.2)]],0),(None,None))
    def test_synthetic_series(self):
        start=dt.datetime(2026,12,5)
        h={'time':[(start+dt.timedelta(hours=i)).isoformat() for i in range(96)]}
        for i in range(5):
            suffix=f'_member{i:02}'
            h['snowfall'+suffix]=[.2]*96;h['temperature_2m'+suffix]=[-2]*96;h['weather_code'+suffix]=[71]*96
        c,d=update.score(h,[dt.date(2026,12,7)])[0];self.assertGreater(c,0);self.assertGreater(d,0);self.assertLessEqual(c+d,1)
if __name__=='__main__':unittest.main()
