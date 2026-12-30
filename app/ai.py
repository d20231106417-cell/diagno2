"""AI layer: loads the trained models and turns topic scores into predictions + explanations."""
import json

import joblib
import numpy as np
import pandas as pd

from .config import DISABLE_SHAP, MODEL_DIR, TOPIC_CODES, TOPIC_NAMES

try:  # SHAP is optional: the system falls back to an approximation if it is missing
    if DISABLE_SHAP:
        raise ImportError('SHAP disabled by DIAGNO_DISABLE_SHAP')
    import shap
    SHAP_AVAILABLE = True
except Exception:  # pragma: no cover
    shap = None
    SHAP_AVAILABLE = False

_S = {"rf": None, "km": None, "profiles": None, "metrics": None, "explainers": {}}
MODEL_FILE = MODEL_DIR / "math_weakness_model.pkl"


def load():
    """Load models (training them first if the .pkl files do not exist yet)."""
    if _S["rf"] is None:
        if not MODEL_FILE.exists():
            print("No trained model found - training now (about 10 seconds)...")
            from ml.train_model import train
            train(verbose=False)
        _S["rf"] = joblib.load(MODEL_FILE)
        _S["km"] = joblib.load(MODEL_DIR / "kmeans_cluster.pkl")
        _S["profiles"] = json.loads((MODEL_DIR / "cluster_profiles.json").read_text())
        _S["metrics"] = json.loads((MODEL_DIR / "metrics.json").read_text())
    return _S


def cluster_profiles():
    return load()["profiles"]


def metrics():
    return load()["metrics"]


def predict(X: np.ndarray):
    """X: (n_students, 8) topic scores -> (weak probabilities (n,8), cluster ids (n,))."""
    s = load()
    df = pd.DataFrame(X, columns=TOPIC_CODES)
    probs = np.column_stack([p[:, 1] for p in s["rf"].predict_proba(df)])
    return probs, s["km"].predict(df)


def _class1(sv):
    if isinstance(sv, list):
        return np.asarray(sv[1])
    sv = np.asarray(sv)
    return sv[:, :, 1] if sv.ndim == 3 else sv


def contributions(X: np.ndarray):
    """Returns array (n_students, n_target_topics, n_feature_topics).
    Positive value = that feature pushes the student TOWARD 'weak' for that target topic."""
    s = load()
    n = X.shape[0]
    out = np.zeros((n, len(TOPIC_CODES), len(TOPIC_CODES)))
    for j, est in enumerate(s["rf"].estimators_):
        if SHAP_AVAILABLE:
            if j not in s["explainers"]:
                s["explainers"][j] = shap.TreeExplainer(est)
            out[:, j, :] = _class1(s["explainers"][j].shap_values(X))
        else:  # approximation: importance x how far below the pass mark
            imp = est.feature_importances_
            out[:, j, :] = imp * ((50 - X) / 20.0)
    return out


def top_factors(contrib_row: np.ndarray, scores: np.ndarray, k=3):
    """contrib_row: (8,) contributions for one student & one target topic."""
    order = np.argsort(-contrib_row)
    items = []
    for i in order[:k]:
        if contrib_row[i] <= 0.005:
            continue
        items.append({"topic": TOPIC_CODES[i], "name": TOPIC_NAMES[TOPIC_CODES[i]],
                      "impact": round(float(contrib_row[i]), 3), "score": float(scores[i])})
    return items
