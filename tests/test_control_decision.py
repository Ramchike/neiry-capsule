import unittest
from lesson_2.control import Decision


class DecisionTest(unittest.TestCase):
    def test_short_transition_keeps_direction(self):
        decision = Decision()
        self.assertEqual(decision.update(0, True, 0), 'S')
        self.assertEqual(decision.update(0, True, .31), 'F,100')
        self.assertEqual(decision.update(1, True, .4), 'F,100')
        self.assertEqual(decision.update(0, True, .5), 'F,100')
        self.assertEqual(decision.update(1, True, .6), 'F,100')
        self.assertEqual(decision.update(1, True, .91), 'B,100')
        self.assertEqual(decision.update(0, True, 1), 'B,100')
        self.assertEqual(decision.update(0, True, 1.31), 'F,100')

    def test_missing_signal_stops_immediately(self):
        decision = Decision()
        decision.update(1, True, 0)
        self.assertEqual(decision.update(1, True, .31), 'B,100')
        self.assertEqual(decision.update(None, False, .32), 'S')


if __name__ == '__main__':
    unittest.main()
