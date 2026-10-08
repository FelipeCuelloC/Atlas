"""Small statistics helpers (numpy only)."""

from __future__ import annotations

import numpy as np


def percentile_rank(history: np.ndarray, value: float) -> float:
    """100 * share of non-NaN ``history`` values <= ``value`` (0..100)."""
    data = np.asarray(history, dtype=float)
    data = data[np.isfinite(data)]
    if data.size == 0 or not np.isfinite(value):
        return float("nan")
    return 100.0 * float(np.sum(data <= value)) / data.size


def zscore(history: np.ndarray, value: float) -> float:
    """(value - mean) / sample std of ``history``; NaN if undefined."""
    data = np.asarray(history, dtype=float)
    data = data[np.isfinite(data)]
    if data.size < 2 or not np.isfinite(value):
        return float("nan")
    std = float(data.std(ddof=1))
    if std <= 0:
        return float("nan")
    return (value - float(data.mean())) / std


def pca(changes: np.ndarray) -> dict:
    """PCA of the covariance of ``changes`` (observations x variables).

    Rows with any NaN are dropped. Returns ``explained`` (variance shares, descending),
    ``loadings`` (one row per component; sign fixed so the largest-magnitude loading is
    positive) and ``n`` (rows used). With k variables, k components span all the variance.
    """
    data = np.asarray(changes, dtype=float)
    if data.ndim != 2:
        raise ValueError("changes debe ser una matriz observaciones x variables")
    data = data[np.all(np.isfinite(data), axis=1)]
    n, k = data.shape
    if n < k + 1:
        return {"explained": [], "loadings": [], "n": int(n)}
    cov = np.cov(data, rowvar=False)
    values, vectors = np.linalg.eigh(cov)
    order = np.argsort(values)[::-1]
    values = np.clip(values[order], 0.0, None)
    vectors = vectors[:, order]
    for j in range(k):
        if vectors[np.argmax(np.abs(vectors[:, j])), j] < 0:
            vectors[:, j] = -vectors[:, j]
    total = float(values.sum())
    explained = [float(v / total) if total > 0 else float("nan") for v in values]
    return {
        "explained": explained,
        "loadings": [[float(v) for v in vectors[:, j]] for j in range(k)],
        "n": int(n),
    }
