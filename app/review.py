"""Expert review study.

A teacher looks at made-up (synthetic) student profiles and ticks the topics where the student is likely to
struggle next time. The teacher never sees the AI's answer. On the admin side the answers are compared with the
AI, with the simple "score below 50" rule, and with the simulated outcome.
"""
import csv
import io

import numpy as np
from fastapi import HTTPException
from sqlalchemy.orm import Session

from . import ai
from .config import PASS_MARK, TOPIC_CODES, TOPIC_NAMES
from .models import ReviewJudgement, ReviewProfile, ReviewScore, Topic, User

REVIEW_N, REVIEW_SEED = 40, 2026  # training used seed 42, so these profiles are unseen by the model


def _code_by_id(db: Session):
    return {t.id: t.code for t in db.query(Topic).all()}


def ensure_review_set(db: Session):
    if db.query(ReviewProfile).count() > 0:
        return
    tid = {t.code: t.id for t in db.query(Topic).all()}
    if len(tid) < len(TOPIC_CODES):
        return
    from ml.data_gen import generate_students
    df = generate_students(REVIEW_N, REVIEW_SEED)
    for i in range(REVIEW_N):
        p = ReviewProfile(label=f"Profile {i + 1}")
        db.add(p)
        db.flush()
        for code in TOPIC_CODES:
            db.add(ReviewScore(profile_id=p.id, topic_id=tid[code], score=float(df.loc[i, code]),
                               sim_weak=bool(df.loc[i, f"weak_{code}"])))
    db.commit()


def profiles_for(db: Session, user: User):
    """Profiles with scores and the caller's own answers. Contains NO AI output (blind review)."""
    code = _code_by_id(db)
    profs = db.query(ReviewProfile).order_by(ReviewProfile.id).all()
    scores = {}
    for s in db.query(ReviewScore).all():
        scores.setdefault(s.profile_id, {})[code[s.topic_id]] = s.score
    mine = {}
    for j in db.query(ReviewJudgement).filter(ReviewJudgement.reviewer_id == user.id).all():
        mine.setdefault(j.profile_id, {})[code[j.topic_id]] = j.needs_attention
    out = [{"id": p.id, "label": p.label, "scores": scores.get(p.id, {}), "mine": mine.get(p.id)} for p in profs]
    done = sum(1 for p in out if p["mine"] and len(p["mine"]) == len(TOPIC_CODES))
    return {"total": len(out), "done": done, "profiles": out}


def save_judgement(db: Session, user: User, pid: int, attention):
    if not db.get(ReviewProfile, pid):
        raise HTTPException(404, "Profile not found.")
    tid = {t.code: t.id for t in db.query(Topic).all()}
    for code in TOPIC_CODES:
        flag = code in attention
        j = db.query(ReviewJudgement).filter_by(reviewer_id=user.id, profile_id=pid, topic_id=tid[code]).first()
        if j:
            j.needs_attention = flag
        else:
            db.add(ReviewJudgement(reviewer_id=user.id, profile_id=pid, topic_id=tid[code], needs_attention=flag))
    db.commit()
    return profiles_for(db, user)


def reset_mine(db: Session, user: User) -> int:
    n = db.query(ReviewJudgement).filter(ReviewJudgement.reviewer_id == user.id).delete()
    db.commit()
    return n


def mine_csv(db: Session, user: User) -> str:
    data = profiles_for(db, user)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["profile", "topic", "score", "needs_attention"])
    for p in data["profiles"]:
        m = p["mine"] or {}
        for c in TOPIC_CODES:
            w.writerow([p["label"], TOPIC_NAMES[c], p["scores"].get(c), int(m[c]) if c in m else ""])
    return buf.getvalue()


# ------------------------------------------------------------------ statistics (admin side)
def _kappa(a, b):
    a, b = np.asarray(a, int).ravel(), np.asarray(b, int).ravel()
    if len(a) == 0:
        return None
    po = float((a == b).mean())
    pa, pb = float(a.mean()), float(b.mean())
    pe = pa * pb + (1 - pa) * (1 - pb)
    return None if pe >= 1 else round((po - pe) / (1 - pe), 3)


def _compare(ref, pred):
    """Agreement of `pred` with the reference `ref` (both 0/1 arrays)."""
    ref, pred = np.asarray(ref, int).ravel(), np.asarray(pred, int).ravel()
    n = len(ref)
    if n == 0:
        return None
    tp = int(((ref == 1) & (pred == 1)).sum())
    fp = int(((ref == 0) & (pred == 1)).sum())
    fn = int(((ref == 1) & (pred == 0)).sum())
    tn = n - tp - fp - fn
    div = lambda a, b: round(a / b, 3) if b else None
    p, r = div(tp, tp + fp), div(tp, tp + fn)
    f1 = round(2 * p * r / (p + r), 3) if (p and r) else (0.0 if p is not None and r is not None else None)
    return {"n": n, "agreement": round((tp + tn) / n, 3), "precision": p, "recall": r, "f1": f1,
            "kappa": _kappa(ref, pred), "tp": tp, "fp": fp, "fn": fn, "tn": tn}


def _matrix(db: Session):
    code = _code_by_id(db)
    profs = db.query(ReviewProfile).order_by(ReviewProfile.id).all()
    idx = {p.id: i for i, p in enumerate(profs)}
    X = np.zeros((len(profs), len(TOPIC_CODES)))
    sim = np.zeros((len(profs), len(TOPIC_CODES)), dtype=int)
    for s in db.query(ReviewScore).all():
        i, j = idx[s.profile_id], TOPIC_CODES.index(code[s.topic_id])
        X[i, j], sim[i, j] = s.score, int(s.sim_weak)
    probs = ai.predict(X)[0] if len(profs) else np.zeros_like(X)
    return profs, idx, X, sim, probs


def results(db: Session):
    profs, idx, X, sim, probs = _matrix(db)
    total = len(profs)
    ai_flag, rule = (probs >= 0.5).astype(int), (X < PASS_MARK).astype(int)
    code = _code_by_id(db)
    users = {u.id: u for u in db.query(User).all()}
    mats = {}
    for j in db.query(ReviewJudgement).all():
        if j.profile_id in idx:
            m = mats.setdefault(j.reviewer_id, -np.ones((total, len(TOPIC_CODES)), dtype=int))
            m[idx[j.profile_id], TOPIC_CODES.index(code[j.topic_id])] = int(j.needs_attention)
    reviewers, complete = [], {}
    for rid, m in mats.items():
        rows = np.where((m >= 0).all(axis=1))[0]
        u = users.get(rid)
        e = {"id": rid, "name": u.name if u else "-", "email": u.email if u else "-", "done": int(len(rows)),
             "complete": bool(total and len(rows) == total)}
        if len(rows):
            T = m[rows]
            e["ai"], e["rule"], e["vs_simulated"] = _compare(T, ai_flag[rows]), _compare(T, rule[rows]), _compare(sim[rows], T)
        if e["complete"]:
            complete[rid] = m
        reviewers.append(e)
    reviewers.sort(key=lambda e: e["name"])
    out = {"total_profiles": total, "reviewers": reviewers, "pooled": None, "inter_rater": None,
           "ai_vs_simulated": _compare(sim, ai_flag) if total else None,
           "rule_vs_simulated": _compare(sim, rule) if total else None}
    if complete:
        k = len(complete)
        T = np.vstack(list(complete.values()))
        out["pooled"] = {"n_reviewers": k, "ai": _compare(T, np.vstack([ai_flag] * k)), "rule": _compare(T, np.vstack([rule] * k)),
                         "per_topic": {c: _compare(np.concatenate([m[:, j] for m in complete.values()]), np.tile(ai_flag[:, j], k))
                                       for j, c in enumerate(TOPIC_CODES)}}
    if len(complete) >= 2:
        a, b = list(complete.values())[:2]
        out["inter_rater"] = _compare(a, b)
    return out


def export_csv(db: Session) -> str:
    profs, idx, X, sim, probs = _matrix(db)
    code, label = _code_by_id(db), {p.id: p.label for p in profs}
    users = {u.id: u for u in db.query(User).all()}
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["reviewer", "profile", "topic", "score", "teacher_needs_attention", "ai_flag", "ai_weak_probability",
                "rule_flag_below_50", "simulated_weak_next"])
    q = db.query(ReviewJudgement).order_by(ReviewJudgement.reviewer_id, ReviewJudgement.profile_id, ReviewJudgement.topic_id)
    for j in q.all():
        if j.profile_id not in idx:
            continue
        i, k = idx[j.profile_id], TOPIC_CODES.index(code[j.topic_id])
        w.writerow([users[j.reviewer_id].email, label[j.profile_id], TOPIC_NAMES[TOPIC_CODES[k]], X[i, k], int(j.needs_attention),
                    int(probs[i, k] >= 0.5), round(float(probs[i, k]), 3), int(X[i, k] < PASS_MARK), int(sim[i, k])])
    return buf.getvalue()
