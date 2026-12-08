import unittest
from tools.replay_dashboard import replay


class RecordedJourneyTest(unittest.TestCase):
    def test_recorded_calibration_and_decision_path(self):
        result = replay()
        self.assertTrue(result['loss_of_signal_stops'])
        self.assertGreater(result['commands']['test_open']['expected_count'], 0)
        self.assertGreater(result['commands']['test_closed']['expected_count'], 0)


if __name__ == '__main__':
    unittest.main()
