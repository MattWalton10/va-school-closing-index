import os, sys, unittest
from datetime import datetime
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import slot

def at(h, m):
    return datetime(2026, 12, 7, h, m, tzinfo=slot.TZ)

class Slot(unittest.TestCase):
    def test_target(self):
        self.assertEqual(slot.target(at(3, 50)).hour, 5)
        self.assertEqual(slot.target(at(5, 40)).hour, 5)      # late start still counts for 5 AM
        self.assertEqual(slot.target(at(9, 50)).hour, 11)
        self.assertEqual(slot.target(at(14, 50)).hour, 16)
        self.assertEqual(slot.target(at(20, 10)).hour, 21)
        self.assertEqual(slot.target(at(22, 30)).day, 8)      # next is tomorrow 5 AM

    def test_done(self):
        self.assertTrue(slot.already_done(at(4, 52), {"generated": "2026-12-07T04:48-05:00"}))
        self.assertFalse(slot.already_done(at(4, 52), {"generated": "2026-12-06T20:55-05:00"}))
        self.assertFalse(slot.already_done(at(10, 30), {"generated": "2026-12-07T04:55-05:00"}))

if __name__ == "__main__":
    unittest.main()
