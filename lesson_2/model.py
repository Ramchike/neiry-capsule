"""Per-channel alpha classifier. Whole blocks stay out of training."""
import argparse
import csv
import json
from pathlib import Path
import numpy as np


def features(frequencies, spectra):
    f = np.asarray(frequencies)
    mask = (f >= 8) & (f <= 13)
    if np.count_nonzero(mask) < 2:
        raise ValueError("PSD has no alpha band")
    power = np.trapezoid(np.asarray(spectra)[:, mask], f[mask], axis=1)
    if not np.all(np.isfinite(power)) or np.any(power <= 0):
        raise ValueError("Invalid alpha power")
    return np.log(power)


def predict(model, x):
    x = np.asarray(x)
    centers = np.asarray(model["centers"])
    variance = np.asarray(model["variance"])
    distances = np.sum((x - centers) ** 2 / variance, axis=-1)
    if not np.all(np.isfinite(distances)) or np.min(distances) > model.get("max_distance", float("inf")):
        return -1  # unknown means stop
    return int(np.argmin(distances))  # 0 open, 1 closed


def train(path, *, allow_synthetic=False):
    summary = json.loads((path / "summary.json").read_text())
    if not summary.get("completed") or summary.get("error"):
        raise ValueError("A completed recording without contact errors is required")
    if summary.get("device") != "band" and not (allow_synthetic and summary.get("device") == "synthetic"):
        raise ValueError("Training requires a real band recording")
    channels = summary["channels"]
    if not {"T3", "T4", "O1", "O2"}.issubset(channels):
        raise ValueError("All four channels are required")
    if not (path / "contacts.csv").exists():
        raise ValueError("Recording has no contact log; record a new session")
    packets = {}
    with (path / "psd.csv").open() as f:
        for row in csv.DictReader(f):
            if row["block"] == "waiting":
                continue
            packets.setdefault((row["block"], float(row["device_ms"])), []).append(row)
    blocks = {}
    starts = {}
    for (block, timestamp), rows in packets.items():
        starts[block] = min(starts.get(block, timestamp), timestamp)
    for (block, timestamp), rows in packets.items():
        if timestamp - starts[block] < 2000:  # discard cue/eye transition
            continue
        rows.sort(key=lambda row: float(row["hz"]))
        x = features([float(r["hz"]) for r in rows],
                     [[float(r[ch]) for r in rows] for ch in channels])
        blocks.setdefault(block, []).append(x)
    for name in ("open_1", "closed_1", "open_2", "closed_2", "test_open", "test_closed"):
        if len(blocks.get(name, [])) < 5:
            raise ValueError("Not enough stable PSD packets in " + name)
    centers = np.array([np.mean(blocks[name], axis=0) for name in ("open_1", "closed_1")])
    residuals = np.concatenate([np.asarray(blocks[name]) - centers[i]
                               for i, name in enumerate(("open_1", "closed_1"))])
    model = dict(channels=channels, centers=centers.tolist(),
                 variance=np.maximum(np.var(residuals, axis=0), .1).tolist(),
                 feature="log_alpha_8_13_per_channel", source=str(path.resolve()),
                 device=summary["device"])
    training_distances = np.sum(residuals ** 2 / np.asarray(model["variance"]), axis=1)
    model["max_distance"] = max(25.0, float(np.quantile(training_distances, .99)) * 3)
    report = {}
    for name, xs in blocks.items():
        label = int("closed" in name)
        ys = [predict(model, x) for x in xs]
        report[name] = dict(packets=len(xs), accuracy=sum(y == label for y in ys) / len(ys),
                            fraction_closed=sum(y == 1 for y in ys) / len(ys),
                            fraction_unknown=sum(y == -1 for y in ys) / len(ys))
    model["report"] = report
    # This pilot gate is an engineering choice, not a population accuracy estimate.
    model["ready_for_pilot"] = summary["device"] == "band" and all(report[n]["accuracy"] >= .8
        for n in ("open_2", "closed_2", "test_open", "test_closed"))
    return model


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("session", type=Path)
    args = parser.parse_args()
    result = train(args.session)
    target = args.session / "model.json"
    target.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    print(target)
    print(json.dumps(result["report"], indent=2))
    print("Ready for pilot:", result["ready_for_pilot"])
