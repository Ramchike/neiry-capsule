"""Признаки PSD из записи урока 2 и проверка команды на новом сеансе."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.discriminant_analysis import LinearDiscriminantAnalysis
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import balanced_accuracy_score, confusion_matrix, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC


RANDOM_STATE = 42
CHANNELS = ("O1", "O2")
LABELS = {
    "open_1": 0, "closed_1": 1, "open_2": 0, "closed_2": 1,
    "test_open": 0, "test_closed": 1,
}
TRANSITION_MS = 2000
WINDOW_MS = 2000


def read_recording(directory, *, device="band"):
    """Одна строка признаков на двухсекундное окно, одна метка на блок."""
    directory = Path(directory)
    with (directory / "summary.json").open(encoding="utf-8") as file:
        summary = json.load(file)
    if summary.get("completed") is not True or summary.get("error"):
        raise ValueError(f"{directory.name}: запись урока не завершена")
    if summary.get("device") != device:
        raise ValueError(f"{directory.name}: ожидалась запись источника {device}")
    if not set(CHANNELS) <= set(summary["channels"]):
        raise ValueError(f"{directory.name}: нужны каналы O1 и O2")

    psd = pd.read_csv(directory / "psd.csv", usecols=["device_ms", "block", "hz", *CHANNELS])
    rows = []
    for block, condition in LABELS.items():
        data = psd[psd["block"] == block]
        if data.empty:
            raise ValueError(f"{directory.name}: отсутствует PSD блока {block}")
        first_ms = data["device_ms"].min()
        packets = []
        for timestamp, packet in data.groupby("device_ms", sort=True):
            elapsed_ms = timestamp - first_ms
            if elapsed_ms < TRANSITION_MS:
                continue
            packet = packet.sort_values("hz")
            features = spectrum_features(packet["hz"].to_numpy(), packet[list(CHANNELS)].to_numpy().T)
            if features is not None:
                packets.append({"ms": elapsed_ms, **features})

        if not packets:
            raise ValueError(f"{directory.name}: нет корректных спектров в блоке {block}")

        windows = pd.DataFrame(packets)
        windows["window"] = ((windows["ms"] - TRANSITION_MS) // WINDOW_MS).astype(int)
        for window, frames in windows.groupby("window", sort=True):
            # Короткий хвост блока или одиночный пакет не дают двухсекундного окна.
            if frames["ms"].max() - frames["ms"].min() < WINDOW_MS / 2:
                continue
            rows.append({
                "session": summary["started_at"],
                "block": block,
                "condition": condition,
                "window": int(window),
                **frames.drop(columns=["ms", "window"]).median().to_dict(),
            })

        if not rows or rows[-1]["block"] != block:
            raise ValueError(f"{directory.name}: нет достаточных данных в блоке {block}")
    return pd.DataFrame(rows)


def spectrum_features(frequencies, spectra):
    if (not np.isfinite(frequencies).all() or not np.isfinite(spectra).all()
            or np.any(np.diff(frequencies) <= 0) or np.any(spectra < 0)):
        return None

    powers = {}
    for band, (low, high) in {"alpha": (8, 13), "beta": (13, 30)}.items():
        mask = (frequencies >= low) & (frequencies <= high)
        if mask.sum() < 2:
            return None
        values = np.trapezoid(spectra[:, mask], frequencies[mask], axis=1)
        if np.any(values <= 0):
            return None
        powers[band] = values
    return {
        "alpha_V2": float(powers["alpha"].mean()),
        **{
            f"{channel}_{band}": float(np.log10(values[index]))
            for band, values in powers.items()
            for index, channel in enumerate(CHANNELS)
        },
    }


FEATURES = [f"{channel}_{band}" for band in ("alpha", "beta") for channel in CHANNELS]


def compare_models(train, test):
    if set(train["session"]) & set(test["session"]):
        raise ValueError("Сеанс уже использован для обучения")
    for frame in (train, test):
        if set(frame["condition"]) != {0, 1}:
            raise ValueError("В обучении и проверке нужны оба состояния")

    baseline = train.groupby(["session", "block", "condition"])["alpha_V2"].median()
    threshold = baseline.groupby("condition").median().mean()
    models = {
        "Логистическая регрессия": make_pipeline(StandardScaler(), LogisticRegression(random_state=RANDOM_STATE)),
        "LDA": make_pipeline(StandardScaler(), LinearDiscriminantAnalysis()),
        "SVM": make_pipeline(StandardScaler(), SVC()),
    }
    result = test.copy()
    result["Альфа-порог"] = test["alpha_V2"] - threshold
    for name, model in models.items():
        model.fit(train[FEATURES], train["condition"])
        result[name] = model.decision_function(test[FEATURES])

    # Сравниваем целые пробы. Соседние окна внутри одной пробы зависимы.
    scores = []
    for name in ["Альфа-порог", *models]:
        blocks = result.groupby(["session", "block", "condition"], sort=False)[name].median().reset_index()
        expected = blocks["condition"]
        predicted = blocks[name] > 0
        scores.append({
            "модель": name,
            "ROC-AUC": roc_auc_score(expected, blocks[name]),
            "balanced accuracy": balanced_accuracy_score(expected, predicted),
            "матрица ошибок": confusion_matrix(expected, predicted, labels=[0, 1]).tolist(),
        })
    return pd.DataFrame(scores), result, float(threshold)
