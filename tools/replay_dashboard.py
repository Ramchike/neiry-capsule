"""Replay recorded EEG through current calibration and car decisions without BLE."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from lesson_2.calibration import Calibration
from lesson_2.control import Decision
from lesson_2.model import predict
from tools.replay_calibration import CHANNELS, NAMES, load_spectra


def replay():
    spectra = load_spectra()
    calibration = Calibration(CHANNELS)
    names = [name for pair in NAMES for name in pair]
    for block, name in enumerate(names):
        start = block * 20
        calibration.begin(start)
        for elapsed, vector in spectra[name]:
            calibration.record(vector, start + elapsed)
        calibration.tick(start + 10, True)
    model = calibration.model()
    decision = Decision()
    results = {}
    for block, name in enumerate(names[-2:]):
        outputs = []
        for elapsed, vector in spectra[name]:
            now = 200 + block * 20 + elapsed
            label = predict(model, vector)
            outputs.append(decision.update(label, True, now))
        expected = 'B,100' if 'closed' in name else 'F,100'
        results[name] = {'windows': len(outputs), 'expected': expected,
                         'expected_count': outputs.count(expected),
                         'other_direction_count': sum(c not in ('S', expected) for c in outputs),
                         'stop_count': outputs.count('S')}
    # Exercise exactly the current Decision fail-safe without claiming BLE or wheel movement.
    stopped = decision.update(None, False, 300) == 'S'
    if not stopped:
        raise AssertionError('Decision did not stop on signal loss')
    return {'source': 'recorded processed EEG, reconstructed overlapping spectra',
            'note': '0.5-second replay steps; not native SDK PSD, BLE, physical movement or latency',
            'ready_for_pilot': model['ready_for_pilot'], 'control_blocks': model['report'],
            'commands': results, 'loss_of_signal_stops': stopped}


if __name__ == '__main__':
    print(json.dumps(replay(), ensure_ascii=False, indent=2))
