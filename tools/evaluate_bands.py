"""Compare spectral features on whole held-out blocks of the public Dec 8 recording."""
import csv
import gzip
import itertools
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'datasets/2026-12-08-session'
BLOCKS = ('open_1', 'closed_1', 'open_2', 'closed_2', 'test_open', 'test_closed')
CHANNELS = ('O1', 'T3', 'T4', 'O2')


def load_windows():
    groups = {name: [] for name in BLOCKS}
    with gzip.open(DATA / 'eeg.csv.gz', 'rt', newline='') as f:
        for row in csv.DictReader(f):
            if row['block'] in groups:
                groups[row['block']].append([float(row['device_ms'])] + [float(row['processed_' + ch]) for ch in CHANNELS])
    fs = int(json.loads((DATA / 'summary.json').read_text())['sample_rate_hz'])
    result = {}
    for name, rows in groups.items():
        samples = np.asarray(rows)
        if np.any(np.diff(samples[:, 0]) != 1000 / fs):
            raise ValueError(f'Timing gap in {name}')
        # Skip the cue transition and use independent two-second windows.
        values = samples[2 * fs:, 1:]
        windows = [values[i:i + 2 * fs] for i in range(0, len(values) - 2 * fs + 1, 2 * fs)]
        if not windows:
            raise ValueError(f'No windows in {name}')
        x = np.asarray(windows)
        x -= x.mean(axis=1, keepdims=True)
        taper = np.hanning(2 * fs)
        density = abs(np.fft.rfft(x * taper[None, :, None], axis=1)) ** 2
        result[name] = density
    return np.fft.rfftfreq(2 * fs, 1 / fs), result


def extract(freq, psd, low, high, channels, ratio=False):
    def band(lo, hi):
        mask = (freq >= lo) & (freq <= hi)
        return np.trapezoid(psd[:, mask][:, :, channels], freq[mask], axis=1)
    power = band(low, high)
    if ratio:
        power = power / np.maximum(band(13, 30), 1e-30)
    return np.log(np.maximum(power, 1e-30))


def evaluate(features, pair):
    train = [name for i, name in enumerate(BLOCKS) if i // 2 != pair]
    test = BLOCKS[2 * pair:2 * pair + 2]
    centers = np.array([np.concatenate([features[name] for name in train if ('closed' in name) == bool(c)]).mean(axis=0) for c in (0, 1)])
    residual = np.concatenate([features[name] - centers[int('closed' in name)] for name in train])
    variance = np.maximum(np.var(residual, axis=0), .1)
    metrics = {}
    for name in test:
        distance = ((features[name][:, None, :] - centers[None, :, :]) ** 2 / variance).sum(axis=2)
        predicted = np.argmin(distance, axis=1)
        expected = int('closed' in name)
        wrong = predicted != expected
        longest = current = 0
        for flag in wrong:
            current = current + 1 if flag else 0
            longest = max(longest, current)
        metrics[name] = {'windows': len(predicted), 'accuracy': round(float(np.mean(~wrong)), 4), 'longest_error_s': 2 * longest}
    return metrics


def main():
    freq, blocks = load_windows()
    variants = [
        ('alpha_8_13_occipital', 8, 13, [0, 3], False),
        ('alpha_8_13_all', 8, 13, [0, 1, 2, 3], False),
        ('alpha_8_13_temporal', 8, 13, [1, 2], False),
        ('theta_4_8_occipital', 4, 8, [0, 3], False),
        ('low_alpha_8_10_occipital', 8, 10, [0, 3], False),
        ('high_alpha_10_13_occipital', 10, 13, [0, 3], False),
        ('wide_6_14_occipital', 6, 14, [0, 3], False),
        ('beta_13_30_occipital', 13, 30, [0, 3], False),
        ('alpha_beta_ratio_occipital', 8, 13, [0, 3], True),
    ]
    results = {}
    for name, low, high, channels, ratio in variants:
        xs = {k: extract(freq, v, low, high, channels, ratio) for k, v in blocks.items()}
        folds = [evaluate(xs, i) for i in range(3)]
        scores = [v['accuracy'] for fold in folds for v in fold.values()]
        results[name] = {'balanced_block_accuracy': round(float(np.mean(scores)), 4), 'folds': folds}
    # Reproduce 10-second calibration blocks: omit two seconds, leaving four windows.
    alpha = {k: extract(freq, v[:4], 8, 13, [0, 3]) for k, v in blocks.items()}
    protocols = {}
    for training_pairs in (1, 2):
        folds = []
        for held_out in range(3):
            available = [i for i in range(3) if i != held_out]
            for selected in itertools.combinations(available, training_pairs):
                training = [BLOCKS[2 * i + j] for i in selected for j in (0, 1)]
                centers = np.array([np.concatenate([alpha[n] for n in training if ('closed' in n) == bool(c)]).mean(axis=0) for c in (0, 1)])
                residual = np.concatenate([alpha[n] - centers[int('closed' in n)] for n in training])
                variance = np.maximum(np.var(residual, axis=0), .1)
                result = {}
                for name in BLOCKS[2 * held_out:2 * held_out + 2]:
                    distances = ((alpha[name][:, None, :] - centers[None, :, :]) ** 2 / variance).sum(axis=2)
                    pred = np.argmin(distances, axis=1)
                    result[name] = float(np.mean(pred == int('closed' in name)))
                folds.append({'train_pairs': list(selected), 'held_out_pair': held_out, 'accuracy': result})
        protocols[str(2 * training_pairs + 2)] = {'folds': folds, 'mean_block_accuracy': round(float(np.mean([x for f in folds for x in f['accuracy'].values()])), 4)}
    out = {'short_protocols': protocols, 'method': 'two-second non-overlapping Hann windows of processed EEG, first two seconds omitted, leave-one-open/closed-pair-out; selection is exploratory', 'variants': results}
    target = ROOT / 'experiments/2026-12-08/band-comparison.json'
    target.write_text(json.dumps(out, indent=2, ensure_ascii=False) + '\n')
    print(target)
    for name, data in results.items():
        print(name, data['balanced_block_accuracy'])


if __name__ == '__main__':
    main()
