"""Compare alpha-power changes in a local recording and PhysioNet baselines."""
import argparse
import csv
import json
from pathlib import Path

import numpy as np

CHANNELS = ("O1", "O2")
PAIRS = (("open_1", "closed_1"), ("open_2", "closed_2"), ("test_open", "test_closed"))


def read_edf(path):
    data = path.read_bytes()
    assert data[192:236].decode("ascii").strip() == "EDF+C", path
    header_bytes = int(data[184:192])
    n_records = int(data[236:244])
    record_seconds = float(data[244:252])
    n_signals = int(data[252:256])
    assert header_bytes == 256 * (n_signals + 1), path
    offset = 256

    def columns(width):
        nonlocal offset
        start = offset
        offset += width * n_signals
        return [data[i:i + width].decode("ascii").strip() for i in range(start, offset, width)]

    labels = [label.rstrip(".").upper() for label in columns(16)]
    columns(80)
    columns(8)
    physical_min, physical_max, digital_min, digital_max = [
        np.array(columns(8), dtype=float) for _ in range(4)
    ]
    columns(80)
    n_samples = np.array(columns(8), dtype=int)
    indices = [labels.index(ch) for ch in CHANNELS]
    samples_per_record = int(n_samples.sum())
    record = np.frombuffer(data[header_bytes:], dtype="<i2").reshape(n_records, samples_per_record)
    n = n_samples[indices[0]]
    assert n == n_samples[indices[1]] and n / record_seconds == 160, path
    scaled = []
    for i in indices:
        index = int(n_samples[:i].sum())
        scale = (physical_max[i] - physical_min[i]) / (digital_max[i] - digital_min[i])
        x = (record[:, index:index + n].reshape(-1).astype(float) - digital_min[i]) * scale + physical_min[i]
        scaled.append(x)
    return np.stack(scaled, axis=-1), int(n / record_seconds)


def window_powers(values, fs):
    length = fs * 2
    assert len(values) >= length
    taper = np.hanning(length)
    norm = fs * np.sum(taper ** 2)
    times = np.arange(length) - (length - 1) / 2
    trend_norm = np.sum(times ** 2)
    hz = np.fft.rfftfreq(length, 1 / fs)
    band = (hz >= 8) & (hz <= 13)
    powers = []
    for start in range(0, len(values) - length + 1, fs):
        segment = values[start:start + length]
        centered = segment - segment.mean(axis=0)
        slope = (times[:, None] * centered).sum(axis=0) / trend_norm
        detrended = centered - times[:, None] * slope
        spectrum = np.fft.rfft(detrended * taper[:, None], axis=0)
        density = 2 * abs(spectrum) ** 2 / norm
        powers.append(np.trapezoid(density[band], hz[band], axis=0))
    return np.array(powers)


def local_segments(session):
    blocks = {block: [] for pair in PAIRS for block in pair}
    with (session / "eeg.csv").open() as f:
        for row in csv.DictReader(f):
            if row["block"] not in blocks:
                continue
            blocks[row["block"]].append([float(row["device_ms"])] + [
                float(row[f"{kind}_{ch}"]) for kind in ("raw", "processed") for ch in CHANNELS
            ])
    fs = int(json.loads((session / "summary.json").read_text())["sample_rate_hz"])
    metrics = {}
    for block, samples in blocks.items():
        samples = np.asarray(samples)
        assert np.all(np.diff(samples[:, 0]) == 1_000 / fs), f"Timing gap in {block}"
        samples = samples[2 * fs:20 * fs, 1:]
        values = window_powers(samples, fs)
        metrics[block] = {
            "posterior_raw": float(np.median(values[:, :2].mean(axis=1))),
            "posterior_processed": float(np.median(values[:, 2:].mean(axis=1))),
        }
    return metrics


def external_ratios(reference):
    results = {}
    for i in range(1, 11):
        subject = f"S{i:03d}"
        both = []
        for run in (1, 2):
            data, fs = read_edf(reference / f"{subject}R{run:02d}.edf")
            assert len(data) >= fs * 60, subject
            powers = []
            for start in (0, 20, 40):
                segment = data[(start + 2) * fs:(start + 20) * fs]
                powers.append(float(np.median(window_powers(segment, fs).mean(axis=1))))
            both.append(powers)
        results[subject] = float(np.median(np.asarray(both[1]) / both[0]))
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session", type=Path, help="Local session with eeg.csv and summary.json")
    parser.add_argument("reference", type=Path, help="Folder containing PhysioNet S001R01.edf through S010R02.edf")
    args = parser.parse_args()
    local = local_segments(args.session)
    reference = external_ratios(args.reference)
    report = {
        metric: {
            f"{closed}/{opened}": local[closed][metric] / local[opened][metric]
            for opened, closed in PAIRS
        }
        for metric in ("posterior_raw", "posterior_processed")
    }
    report["reference_closed_over_open"] = reference
    report["reference_median"] = float(np.median(list(reference.values())))
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
