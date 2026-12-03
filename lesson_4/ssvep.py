"""Распознавание размеченных SSVEP-проб по сырой ЭЭГ O1/O2."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.linalg import orth


CHANNELS = ("raw_O1", "raw_O2")
IDLE = "покой"
HARMONICS = 2


def cca_scores(eeg, fs, targets):
    """Первая каноническая корреляция с синусом и косинусом каждой гармоники."""
    eeg = np.asarray(eeg, dtype=float)
    frequencies = np.asarray(list(targets.values()), dtype=float)
    if (eeg.ndim != 2 or eeg.shape[0] < 2 * HARMONICS + 2
            or eeg.shape[1] != len(CHANNELS) or not np.isfinite(eeg).all()):
        raise ValueError("Ожидается конечная матрица отсчетов O1/O2")
    if (len(frequencies) < 2 or IDLE in targets or not np.isfinite(fs) or fs <= 0
            or not np.isfinite(frequencies).all() or np.any(frequencies <= 0)
            or np.any(frequencies * HARMONICS >= fs / 2)):
        raise ValueError("Нужны разные частоты мишеней с гармониками ниже частоты Найквиста")

    resolution = fs / len(eeg)
    all_frequencies = np.sort(np.outer(frequencies, np.arange(1, HARMONICS + 1)).ravel())
    if np.any(np.diff(all_frequencies) < resolution):
        raise ValueError("Метки частот или их гармоники слишком близки для длины окна")

    centered = eeg - eeg.mean(axis=0)
    if np.any(np.ptp(eeg, axis=0) == 0):
        raise ValueError("Плоский сигнал на одном из затылочных каналов")
    eeg_basis = orth(centered)
    times = np.arange(len(eeg)) / fs
    scores = {}
    for label, hz in targets.items():
        phases = 2 * np.pi * times[:, None] * hz * np.arange(1, HARMONICS + 1)
        reference = np.column_stack((np.sin(phases), np.cos(phases)))
        reference_basis = orth(reference - reference.mean(axis=0))
        scores[label] = float(np.clip(np.linalg.svd(eeg_basis.T @ reference_basis, compute_uv=False)[0], 0, 1))
    return scores


def read_trials(directory, targets, *, seconds=3, settling_ms=250):
    """Считывает метки в шкале device_ms, как в eeg.csv урока 2."""
    directory = Path(directory)
    with (directory / "summary.json").open(encoding="utf-8") as file:
        summary = json.load(file)
    if summary.get("device") != "band" or summary.get("completed") is not True or summary.get("error"):
        raise ValueError("Нужна завершенная запись с повязки без ошибок")
    fs = float(summary["sample_rate_hz"])
    if (not np.isfinite(fs) or fs <= 0 or not np.isfinite(seconds) or seconds <= 0
            or not np.isfinite(settling_ms) or settling_ms < 0):
        raise ValueError("Проверьте частоту дискретизации и параметры окна")
    trial_file = directory / "ssvep_trials.csv"
    labels = pd.read_csv(trial_file, usecols=["trial", "target", "start_device_ms", "end_device_ms"])
    labels = labels.sort_values("start_device_ms")
    if (labels.empty or labels.isna().any().any() or not labels["trial"].is_unique
            or not set(labels["target"]) <= {*targets, IDLE}
            or not np.isfinite(labels[["start_device_ms", "end_device_ms"]].to_numpy(dtype=float)).all()):
        raise ValueError("Проверьте идентификаторы, время и названия мишеней")
    if (labels["end_device_ms"].to_numpy()[:-1] > labels["start_device_ms"].to_numpy()[1:]).any():
        raise ValueError("Интервалы проб пересекаются")

    eeg = pd.read_csv(directory / "eeg.csv", usecols=["device_ms", *CHANNELS])
    time_ms = eeg["device_ms"].to_numpy(dtype=float)
    if len(time_ms) < 2 or not np.isfinite(time_ms).all() or np.any(np.diff(time_ms) <= 0):
        raise ValueError("Отсчеты ЭЭГ должны иметь возрастающие метки device_ms")
    period_ms = 1000 / fs
    values = eeg[list(CHANNELS)].to_numpy(dtype=float)
    rows = []
    for trial in labels.itertuples(index=False):
        start = trial.start_device_ms + settling_ms
        grid = start + np.arange(round(seconds * fs)) * period_ms
        if grid.size < 2 or grid[-1] >= trial.end_device_ms:
            raise ValueError(f"{trial.trial}: проба короче окна анализа")
        # Интерполируем только отсчеты внутри размеченной пробы.
        lo = time_ms.searchsorted(grid[0], side="right") - 1
        hi = time_ms.searchsorted(grid[-1], side="left")
        if (lo < 0 or hi >= len(time_ms) or time_ms[lo] < trial.start_device_ms
                or time_ms[hi] >= trial.end_device_ms):
            raise ValueError(f"{trial.trial}: ЭЭГ не покрывает окно")
        stamps = time_ms[lo:hi + 1]
        if np.any(np.diff(stamps) > 1.75 * period_ms):
            raise ValueError(f"{trial.trial}: пропуск отсчетов")
        window = np.column_stack([np.interp(grid, stamps, channel) for channel in values[lo:hi + 1].T])
        rows.append({"session": summary["started_at"], "trial": trial.trial,
                     "target": trial.target, **cca_scores(window, fs, targets)})
    return pd.DataFrame(rows)


def evaluate(calibration, test, targets):
    """Учим стоп на пробах покоя, затем оцениваем другое надевание."""
    names = list(targets)
    expected = {*names, IDLE}
    if set(calibration["session"]) & set(test["session"]):
        raise ValueError("Для проверки нужен отдельный сеанс")
    if set(calibration["target"]) != expected or set(test["target"]) != expected:
        raise ValueError("В обоих сеансах нужны пробы для всех мишеней и покоя")

    idle = np.sort(calibration.loc[calibration["target"] == IDLE, names], axis=1)
    min_score = idle[:, -1].max()
    min_margin = (idle[:, -1] - idle[:, -2]).max()
    scores = test[names].to_numpy()
    ranked = np.sort(scores, axis=1)
    valid = (ranked[:, -1] > min_score) & ((ranked[:, -1] - ranked[:, -2]) > min_margin)
    result = test.copy()
    result["prediction"] = np.where(valid, np.asarray(names)[scores.argmax(axis=1)], IDLE)
    return result, {"min_score": float(min_score), "min_margin": float(min_margin)}


def synthetic_trials(targets, session, seed, fs=250):
    """Искусственные сигналы для проверки кода, не данные участника."""
    rng = np.random.default_rng(seed)
    times = np.arange(3 * fs) / fs
    rows = []
    for index, label in enumerate(rng.permutation([*targets, IDLE] * 8)):
        eeg = rng.normal(0, 1, (len(times), len(CHANNELS)))
        if label != IDLE:
            phase = rng.uniform(-np.pi, np.pi)
            eeg += np.sin(2 * np.pi * targets[label] * times[:, None] + phase) * [0.8, 1.1]
        rows.append({"session": session, "trial": index, "target": label, **cca_scores(eeg, fs, targets)})
    return pd.DataFrame(rows)
