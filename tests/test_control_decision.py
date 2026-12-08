import unittest
from lesson_2.control import Decision


class DecisionTest(unittest.TestCase):
    def test_short_open_transition_does_not_stop(self):
        decision = Decision()
        self.assertEqual(decision.update(1, True, 0), 'S')
        self.assertEqual(decision.update(1, True, 1.01), 'F,100')
        self.assertEqual(decision.update(0, True, 1.1), 'F,100')
        self.assertEqual(decision.update(1, True, 1.2), 'F,100')
        self.assertEqual(decision.update(0, True, 1.3), 'F,100')
        self.assertEqual(decision.update(0, True, 1.61), 'S')

    def test_missing_signal_stops_immediately(self):
        decision = Decision()
        decision.update(1, True, 0)
        self.assertEqual(decision.update(1, True, 1.01), 'F,100')
        self.assertEqual(decision.update(None, False, 1.02), 'S')


if __name__ == '__main__':
    unittest.main()
