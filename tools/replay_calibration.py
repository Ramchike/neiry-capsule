"""Exercise live calibration repeatedly using spectra reconstructed from recorded EEG."""
import csv
import gzip
import itertools
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from lesson_2.calibration import Calibration
from lesson_2.model import features

DATA = ROOT / 'datasets/2026-12-08-session'
NAMES = (('open_1', 'closed_1'), ('open_2', 'closed_2'), ('test_open', 'test_closed'))
CHANNELS = ['O1', 'T3', 'T4', 'O2']


def load_spectra():
    groups = {name: [] for pair in NAMES for name in pair}
    with gzip.open(DATA / 'eeg.csv.gz', 'rt', newline='') as f:
        for row in csv.DictReader(f):
            if row['block'] in groups:
                groups[row['block']].append([float(row['device_ms'])] + [float(row['processed_' + ch]) for ch in CHANNELS])
    fs = int(json.loads((DATA / 'summary.json').read_text())['sample_rate_hz'])
    spectra = {}
    for name, rows in groups.items():
        data = np.asarray(rows)
        if np.any(np.diff(data[:, 0]) != 1000 / fs):
            raise ValueError(f'Timing gap in {name}')
        data = data[:, 1:]
        windows = []
        for end in range(3 * fs, 10 * fs, fs // 2):
            window = data[end - 2 * fs:end]
            window = (window - window.mean(axis=0)) * np.hanning(2 * fs)[:, None]
            power = (abs(np.fft.rfft(window, axis=0)) ** 2).T
            windows.append((end / fs, features(np.fft.rfftfreq(2 * fs, 1 / fs), power)))
        spectra[name] = windows
    return spectra


def main():
    spectra = load_spectra()
    results = []
    for order in itertools.permutations(range(3)):
        calibration = Calibration(CHANNELS)
        for block, name in enumerate(name for pair in order for name in NAMES[pair]):
            start = block * 20
            calibration.begin(start)
            for elapsed, vector in spectra[name]:
                calibration.record(vector, start + elapsed)
            calibration.tick(start + 10, True)
        model = calibration.model()
        results.append({'pair_order': list(order), 'held_out': list(NAMES[order[-1]]),
                        'report': model['report'], 'ready_for_pilot': model['ready_for_pilot']})
    target = ROOT / 'experiments/2026-12-08/calibration-replay.json'
    target.write_text(json.dumps({'method': 'Replay of reconstructed spectra from first 10 seconds of each recorded block, not Capsule SDK PSD or BLE', 'runs': results}, indent=2) + '\n')
    print(target)
    for result in results:
        print(result['pair_order'], result['held_out'], result['report']['5']['accuracy'], result['report']['6']['accuracy'], result['ready_for_pilot'])


if __name__ == '__main__':
    main()
