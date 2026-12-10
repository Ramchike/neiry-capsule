"""Six-block calibration using per-channel alpha power from a live session."""
import json
import csv
import os
import shutil
import tempfile
from datetime import datetime
from pathlib import Path

import numpy as np

from lesson_2.model import predict


class Calibration:
    def __init__(self, channels, *, duration=10, settle=3):
        if not {'O1', 'O2'}.issubset(channels):
            raise ValueError('Нужны каналы O1 и O2')
        self.channels = list(channels)
        self.duration = duration
        self.settle = settle
        self.blocks = [[] for _ in range(6)]
        self.times = [[] for _ in range(6)]
        self.block = 0
        self.started = None
        self.done = False
        self.error = None

    def begin(self, now):
        if self.started is None and not self.done:
            self.started = now

    def record(self, values, now):
        if self.started is not None and not self.done and not self.error and now - self.started >= self.settle:
            self.blocks[self.block].append(np.asarray(values, dtype=float))
            self.times[self.block].append(now - self.started)

    def tick(self, now, good):
        if self.started is None or self.done or self.error:
            return
        if not good:
            self.error = 'Сигнал или контакт потерян во время блока'
            return
        if now - self.started < self.duration:
            return
        if len(self.blocks[self.block]) < 5:
            self.error = 'Недостаточно данных в блоке'
            return
        self.block += 1
        self.started = None
        self.done = self.block == len(self.blocks)

    def message(self, now):
        if self.error:
            return self.error
        if self.done:
            return 'Калибровка завершена'
        cue = 'Откройте глаза' if self.block % 2 == 0 else 'Закройте глаза'
        if self.started is None:
            return f'{self.block + 1}/6. {cue} и нажмите «Начать блок»'
        remaining = max(0, int(np.ceil(self.duration - (now - self.started))))
        return f'{self.block + 1}/6. {cue}. Осталось {remaining} с'

    def model(self):
        if not self.done or self.error:
            raise ValueError('Калибровка не завершена')
        feature_indices = [self.channels.index(channel) for channel in ('O1', 'O2')]
        groups = [np.concatenate([self.blocks[i] for i in indices])[:, feature_indices]
                  for indices in ((0, 2), (1, 3))]
        centers = np.array([group.mean(axis=0) for group in groups])
        residuals = np.concatenate([group - centers[i] for i, group in enumerate(groups)])
        variance = np.maximum(np.var(residuals, axis=0), .1)
        distances = np.sum(residuals ** 2 / variance, axis=1)
        model = dict(channels=self.channels, feature_indices=feature_indices,
                     centers=centers.tolist(), variance=variance.tolist(),
                     feature='log_alpha_8_13_O1_O2', device='band',
                     max_distance=max(25.0, float(np.quantile(distances, .99)) * 3))
        report = {}
        for i, block in enumerate(self.blocks):
            labels = [predict(model, row) for row in block]
            longest = 0.0
            start = None
            for timestamp, label in zip(self.times[i], labels):
                if label != i % 2:
                    if start is None:
                        start = timestamp
                    longest = max(longest, timestamp - start)
                else:
                    start = None
            report[str(i + 1)] = dict(packets=len(labels), accuracy=sum(label == i % 2 for label in labels) / len(labels),
                                      longest_error_s=round(longest, 3))
        model['report'] = report
        model['ready_for_pilot'] = all(report[str(i)]['accuracy'] >= .8 and report[str(i)]['longest_error_s'] < .3
                                       for i in (5, 6))
        model['calibration_blocks'] = 6
        model['protocol'] = dict(block_seconds=self.duration, settle_seconds=self.settle,
                                 training_blocks=[1, 2, 3, 4], test_blocks=[5, 6],
                                 feature='natural_log_integrated_psd_8_13_hz',
                                 states=['open', 'closed'] * 3)
        return model

    def save(self, root, model):
        root = Path(root)
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        directory = root / datetime.now().strftime('%Y%m%d-%H%M%S-%f')
        temporary = Path(tempfile.mkdtemp(prefix='.calibration-', dir=root))
        published = False
        try:
            features_path = temporary / 'alpha-features.csv'
            with features_path.open('w', newline='', encoding='utf-8') as file:
                writer = csv.writer(file)
                writer.writerow(['block', 'elapsed_s', *['log_alpha_' + channel for channel in self.channels]])
                for block, (times, values) in enumerate(zip(self.times, self.blocks), start=1):
                    for elapsed, vector in zip(times, values):
                        writer.writerow([block, elapsed, *vector])
            features_path.chmod(0o600)
            model_path = temporary / 'model.json.part'
            model_path.write_text(json.dumps(model, ensure_ascii=False, indent=2) + '\n')
            model_path.chmod(0o600)
            os.rename(temporary, directory)
            published = True
            os.rename(directory / 'model.json.part', directory / 'model-occipital.json')
        except BaseException:
            shutil.rmtree(temporary, ignore_errors=True)
            if published:
                shutil.rmtree(directory, ignore_errors=True)
            raise
        return directory / 'model-occipital.json'
