"""Synthetic KSSM-style math dataset.

Assumptions encoded in the simulation (state these in your report):
  1. Students have a general ability plus topic-specific variation.
  2. Topics depend on prerequisites (e.g. Fractions -> Ratio, Algebra -> Linear Equations).
  3. A very weak prerequisite causes an extra drop in the dependent topic in the
     NEXT assessment ("cascading gap").
Features  = quiz scores (current assessment), one column per topic.
Labels    = weak_<topic> = 1 if the student's score in the next (final) assessment < 50.
Replace this with real school data when you have it - the pipeline stays the same.
"""
import numpy as np
import pandas as pd

from app.config import PASS_MARK, TOPIC_CODES

PREREQ = {
    "pecahan": ["nombor"],
    "nisbah": ["pecahan"],
    "algebra": ["pecahan"],
    "persamaan": ["algebra"],
    "trigonometri": ["geometri", "algebra"],
}


def generate_students(n=1500, seed=42):
    rng = np.random.default_rng(seed)
    ability = rng.normal(0, 1, n)
    z = {t: 0.75 * ability + rng.normal(0, 0.66, n) for t in TOPIC_CODES}
    z["pecahan"] += 0.35 * z["nombor"]
    z["nisbah"] += 0.35 * z["pecahan"]
    z["algebra"] += 0.30 * z["pecahan"]
    z["persamaan"] += 0.40 * z["algebra"]
    z["trigonometri"] += 0.30 * z["geometri"] + 0.25 * z["algebra"]
    z["statistik"] += 0.20 * z["nombor"]

    mastery = {}
    for t in TOPIC_CODES:
        v = (z[t] - z[t].mean()) / z[t].std()
        mastery[t] = 58 + 14 * v

    final_mastery = dict(mastery)
    for topic, prereqs in PREREQ.items():
        for p in prereqs:
            final_mastery[topic] = final_mastery[topic] - 7 * (mastery[p] < 45)

    df = pd.DataFrame(index=range(n))
    for t in TOPIC_CODES:
        df[t] = np.clip(mastery[t] + rng.normal(0, 8, n), 0, 100).round(0)
    for t in TOPIC_CODES:
        df[f"final_{t}"] = np.clip(final_mastery[t] + rng.normal(0, 8, n), 0, 100).round(0)
    for t in TOPIC_CODES:
        df[f"weak_{t}"] = (df[f"final_{t}"] < PASS_MARK).astype(int)
    return df
