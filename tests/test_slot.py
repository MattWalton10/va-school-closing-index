import os, sys, unittest
from datetime import datetime
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import slot

def at(h, m):
    return datetime(2026, 12, 7, h, m, tzinfo=slot.TZ)

class Slot(unittest.TestCase):
    def test_target(self):
        self.assertEqual(slot.target(at(4, 50)).hour, 6)
        self.assertEqual(slot.target(at(6, 40)).hour, 6)      # late start still counts for 6 AM
        self.assertEqual(slot.target(at(12, 50)).hour, 14)
        self.assertEqual(slot.target(at(21, 30)).day, 8)      # next is tomorrow 6 AM

    def test_done(self):
        self.assertTrue(slot.already_done(at(5, 52), {"generated": "2026-12-07T05:48-05:00"}))
        self.assertFalse(slot.already_done(at(5, 52), {"generated": "2026-12-06T19:55-05:00"}))
        self.assertFalse(slot.already_done(at(13, 30), {"generated": "2026-12-07T05:55-05:00"}))

if __name__ == "__main__":
    unittest.main()
