import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import numpy as np

from lesson_2.calibration import Calibration
from lesson_2.model import predict


class CalibrationTest(unittest.TestCase):
    def test_eight_blocks_save_model_and_features(self):
        calibration = Calibration(['O1', 'T3', 'T4', 'O2'], duration=4, settle=1)
        for block in range(8):
            start = block * 10
            calibration.begin(start)
            for i in range(20):
                value = 2 if block % 2 else 1
                calibration.record(np.log([value, 1, 1, value]), start + 1 + i * .1)
            calibration.tick(start + 4, True)
        self.assertTrue(calibration.done)
        model = calibration.model()
        self.assertEqual(predict(model, np.log([1, 1, 1, 1])), 0)
        self.assertEqual(predict(model, np.log([2, 1, 1, 2])), 1)
        self.assertTrue(model['ready_for_pilot'])
        with tempfile.TemporaryDirectory() as root:
            path = calibration.save(root, model)
            self.assertEqual(json.loads(path.read_text())['calibration_blocks'], 8)
            self.assertEqual(len((path.parent / 'alpha-features.csv').read_text().splitlines()), 161)

    def test_lost_signal_aborts_block(self):
        calibration = Calibration(['O1', 'T3', 'T4', 'O2'])
        calibration.begin(0)
        calibration.tick(1, False)
        calibration.record(np.ones(4), 4)
        self.assertIsNotNone(calibration.error)
        self.assertEqual(calibration.blocks[0], [])

    def test_failed_save_does_not_publish_partial_model(self):
        calibration = Calibration(['O1', 'T3', 'T4', 'O2'])
        with tempfile.TemporaryDirectory() as root:
            with patch('lesson_2.calibration.csv.writer', side_effect=OSError('disk error')):
                with self.assertRaises(OSError):
                    calibration.save(root, {})
            self.assertEqual(list(Path(root).iterdir()), [])


if __name__ == '__main__':
    unittest.main()
