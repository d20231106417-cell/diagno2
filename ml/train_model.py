"""Train the Diagno AI models.  Run from the project root:   python -m ml.train_model

Outputs (models/):
  math_weakness_model.pkl   Random Forest (multi-output: one weak/not-weak label per topic)
  kmeans_cluster.pkl        K-Means student groups
  metrics.json              accuracy / precision / recall / F1 + model comparison
  cluster_profiles.json     human-readable cluster names
  training_log.txt          plain-text experiment log (A251 evidence)
"""
import json
import time

import joblib
import numpy as np
from sklearn.cluster import KMeans
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score, precision_score, recall_score, silhouette_score
from sklearn.model_selection import train_test_split
from sklearn.multioutput import MultiOutputClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeClassifier

from app.config import DATA_DIR, MODEL_DIR, PASS_MARK, TOPIC_CODES, TOPIC_NAMES
from ml.data_gen import generate_students

SEED = 42


def _scores(Y, P):
    acc, pre, rec, f1 = [], [], [], []
    for j in range(Y.shape[1]):
        y, p = Y[:, j], P[:, j]
        acc.append(accuracy_score(y, p))
        pre.append(precision_score(y, p, zero_division=0))
        rec.append(recall_score(y, p, zero_division=0))
        f1.append(f1_score(y, p, zero_division=0))
    summary = {k: round(float(np.mean(v)), 4) for k, v in
               (("accuracy", acc), ("precision", pre), ("recall", rec), ("f1", f1))}
    return summary, acc, pre, rec, f1


def train(verbose=True):
    t0 = time.time()
    log = []

    def say(msg):
        log.append(msg)
        if verbose:
            print(msg)

    df = generate_students(1500, SEED)
    df.to_csv(DATA_DIR / "kssm_math_dataset.csv", index=False)
    say(f"Dataset: {len(df)} students, features={TOPIC_CODES}")

    X = df[TOPIC_CODES]
    Y = df[[f"weak_{t}" for t in TOPIC_CODES]]
    Xtr, Xte, Ytr, Yte = train_test_split(X, Y, test_size=0.2, random_state=SEED)
    say(f"Train/test split: {len(Xtr)} / {len(Xte)} (80/20)")
    say("Weak-label prevalence (test): " + ", ".join(f"{t}={Yte[f'weak_{t}'].mean():.2f}" for t in TOPIC_CODES))

    candidates = {
        "Rule: quiz score < 50": None,
        "Logistic Regression": MultiOutputClassifier(
            make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000, class_weight="balanced"))),
        "Decision Tree": MultiOutputClassifier(
            DecisionTreeClassifier(max_depth=6, min_samples_leaf=5, class_weight="balanced", random_state=SEED)),
        "Random Forest": MultiOutputClassifier(
            RandomForestClassifier(n_estimators=200, max_depth=8, min_samples_leaf=3,
                                   class_weight="balanced", random_state=SEED, n_jobs=-1)),
    }

    comparison, rf = {}, None
    Yte_np = Yte.values
    for name, model in candidates.items():
        if model is None:
            pred = (Xte.values < PASS_MARK).astype(int)
        else:
            model.fit(Xtr, Ytr)
            pred = model.predict(Xte)
        s, *_ = _scores(Yte_np, pred)
        comparison[name] = s
        say(f"{name:<24} acc={s['accuracy']:.3f}  precision={s['precision']:.3f}  "
            f"recall={s['recall']:.3f}  F1={s['f1']:.3f}")
        if name == "Random Forest":
            rf = model

    pred = rf.predict(Xte)
    overall, acc, pre, rec, f1 = _scores(Yte_np, pred)
    per_topic = {t: {"accuracy": round(acc[i], 4), "precision": round(pre[i], 4),
                     "recall": round(rec[i], 4), "f1": round(f1[i], 4)} for i, t in enumerate(TOPIC_CODES)}
    importance = {t: {f: round(float(v), 4) for f, v in zip(TOPIC_CODES, rf.estimators_[i].feature_importances_)}
                  for i, t in enumerate(TOPIC_CODES)}

    # ---- K-Means -------------------------------------------------------
    sil = {}
    for k in range(2, 9):
        km_k = KMeans(n_clusters=k, n_init=10, random_state=SEED).fit(X)
        sil[k] = round(float(silhouette_score(X, km_k.labels_)), 4)
    say("Silhouette by k: " + ", ".join(f"k={k}:{v}" for k, v in sil.items()))
    K = 4  # chosen for teacher-friendly interpretation; silhouette values are logged above
    km = KMeans(n_clusters=K, n_init=10, random_state=SEED).fit(X)
    profiles = {}
    for c in range(K):
        centre = km.cluster_centers_[c]
        order = np.argsort(centre)
        weak = [TOPIC_CODES[i] for i in order if centre[i] < 55][:3]
        label = ("Weak: " + ", ".join(TOPIC_NAMES[t] for t in weak)) if weak else (
            "Strong across topics" if centre.mean() >= 66 else "Average across topics")
        profiles[str(c)] = {"name": f"Group {c + 1} - {label}",
                            "centroid": {t: round(float(centre[i]), 1) for i, t in enumerate(TOPIC_CODES)},
                            "size": int((km.labels_ == c).sum())}
        say(f"Cluster {c}: {profiles[str(c)]['name']} (n={profiles[str(c)]['size']})")

    metrics = {
        "trained_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "dataset": {"rows": len(df), "train": len(Xtr), "test": len(Xte), "features": TOPIC_CODES,
                    "type": "synthetic KSSM-style data (see ml/data_gen.py)"},
        "task": "Multi-output classification: probability the student will score < 50 in each topic in the next assessment",
        "model": "Random Forest (200 trees, max_depth 8, class_weight=balanced)",
        "overall": overall,
        "per_topic": per_topic,
        "comparison": comparison,
        "feature_importance": importance,
        "kmeans": {"k": K, "silhouette_by_k": sil},
    }
    joblib.dump(rf, MODEL_DIR / "math_weakness_model.pkl")
    joblib.dump(km, MODEL_DIR / "kmeans_cluster.pkl")
    (MODEL_DIR / "metrics.json").write_text(json.dumps(metrics, indent=2))
    (MODEL_DIR / "cluster_profiles.json").write_text(json.dumps(profiles, indent=2))
    say(f"Random Forest overall: {overall}")
    say(f"Saved models to {MODEL_DIR}  ({time.time() - t0:.1f}s)")
    (MODEL_DIR / "training_log.txt").write_text("\n".join(log))
    return metrics


if __name__ == "__main__":
    train()
