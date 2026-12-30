import json

import numpy as np
from sqlalchemy.orm import Session

from . import ai
from .config import TOPIC_CODES, TOPIC_NAMES
from .models import AnalysisResult, AnalysisRun, Mark, SchoolClass, Student, Topic, TopicPrediction, User


def risk_level(n_weak: int) -> str:
    return "High" if n_weak >= 4 else "Medium" if n_weak >= 2 else "Low"


def latest_scores(db: Session, student_ids):
    """{student_id: {topic_code: latest score}} - latest by date, then id."""
    out = {sid: {} for sid in student_ids}
    if not student_ids:
        return out
    rows = (db.query(Mark, Topic.code).join(Topic, Topic.id == Mark.topic_id)
            .filter(Mark.student_id.in_(student_ids)).order_by(Mark.taken_on, Mark.id).all())
    for m, code in rows:
        out[m.student_id][code] = m.score
    return out


def run_analysis(db: Session, cls: SchoolClass, user: User) -> AnalysisRun:
    students = db.query(Student).filter(Student.class_id == cls.id).order_by(Student.name).all()
    scores = latest_scores(db, [s.id for s in students])
    ready = [s for s in students if all(c in scores[s.id] for c in TOPIC_CODES)]
    if not ready:
        raise ValueError("No student in this class has scores for all 8 topics yet. Upload marks first.")

    X = np.array([[scores[s.id][c] for c in TOPIC_CODES] for s in ready], dtype=float)
    probs, clusters = ai.predict(X)
    contrib = ai.contributions(X)
    topic_id = {t.code: t.id for t in db.query(Topic).all()}

    run = AnalysisRun(class_id=cls.id, run_by=user.id)
    db.add(run)
    db.flush()
    for i, st in enumerate(ready):
        res = AnalysisResult(run_id=run.id, student_id=st.id, cluster_id=int(clusters[i]))
        db.add(res)
        db.flush()
        for j, code in enumerate(TOPIC_CODES):
            weak = bool(probs[i, j] >= 0.5)
            expl = ai.top_factors(contrib[i, j], X[i]) if weak else []
            db.add(TopicPrediction(result_id=res.id, topic_id=topic_id[code], score=float(X[i, j]),
                                   weak_probability=float(probs[i, j]), is_weak=weak,
                                   explanation=json.dumps(expl)))
    db.commit()
    return run


def latest_run(db: Session, class_id: int):
    return (db.query(AnalysisRun).filter(AnalysisRun.class_id == class_id)
            .order_by(AnalysisRun.id.desc()).first())


def run_to_dict(db: Session, run: AnalysisRun):
    code_by_id = {t.id: t.code for t in db.query(Topic).all()}
    results = db.query(AnalysisResult).filter(AnalysisResult.run_id == run.id).all()
    rids = [r.id for r in results]
    preds = (db.query(TopicPrediction).filter(TopicPrediction.result_id.in_(rids)).all() if rids else [])
    by_res = {}
    for p in preds:
        by_res.setdefault(p.result_id, []).append(p)
    students = {s.id: s for s in db.query(Student).filter(Student.class_id == run.class_id).all()}
    profiles = ai.cluster_profiles()

    topic_weak = {c: 0 for c in TOPIC_CODES}
    clusters = {}
    rows = []
    for r in results:
        st = students.get(r.student_id)
        if not st:
            continue
        topics, weak = {}, []
        for p in by_res.get(r.id, []):
            code = code_by_id[p.topic_id]
            topics[code] = {"score": p.score, "prob": round(p.weak_probability, 3), "weak": p.is_weak,
                            "factors": json.loads(p.explanation) if p.explanation else []}
            if p.is_weak:
                weak.append(code)
                topic_weak[code] += 1
        cname = profiles.get(str(r.cluster_id), {}).get("name", f"Group {r.cluster_id + 1}")
        clusters.setdefault(r.cluster_id, {"id": r.cluster_id, "name": cname, "students": []})["students"].append(st.name)
        rows.append({"student_id": st.id, "name": st.name, "matric": st.matric, "cluster_id": r.cluster_id,
                     "cluster_name": cname, "weak_topics": weak, "n_weak": len(weak),
                     "risk": risk_level(len(weak)), "topics": topics})
    rows.sort(key=lambda x: (-x["n_weak"], x["name"]))
    analysed_ids = {r["student_id"] for r in rows}
    incomplete = sorted(s.name for s in students.values() if s.id not in analysed_ids)
    cls = db.get(SchoolClass, run.class_id)
    return {
        "run_id": run.id, "run_at": run.run_at.strftime("%d %b %Y, %H:%M"), "class_id": run.class_id,
        "class_name": cls.name if cls else "", "n_analysed": len(rows),
        "n_high_risk": sum(1 for r in rows if r["risk"] == "High"),
        "n_with_weak": sum(1 for r in rows if r["n_weak"] > 0),
        "topic_weak_counts": topic_weak,
        "clusters": sorted(clusters.values(), key=lambda c: c["id"]),
        "students": rows, "incomplete": incomplete,
        "explain_method": "SHAP" if ai.SHAP_AVAILABLE else "approximation",
    }
