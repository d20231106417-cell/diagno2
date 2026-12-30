"""Diagno API.  Run from the project root:   uvicorn app.main:app --reload"""
import io
import re
import time
from contextlib import asynccontextmanager
from datetime import date, datetime
from typing import Dict, List, Optional

import pandas as pd
from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from . import ai, analysis, pdf, review
from .config import BASE_DIR, PRODUCTION, REPORT_DIR, SCHOOL_NAME, TOPIC_CODES, TOPIC_NAMES
from .db import Base, SessionLocal, engine, get_db
from .models import (ActivityLog, AnalysisRun, Mark, Report, ReviewJudgement, SchoolClass, Student, Topic, User)
from .security import (class_for, create_token, get_current_user, hash_password, require_admin, student_for,
                       verify_password)
from .seed import seed_if_empty


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        seed_if_empty(db)
        review.ensure_review_set(db)
    ai.load()  # trains the model on first run if the .pkl files are missing
    yield


app = FastAPI(title="Diagno", version="1.0", lifespan=lifespan)


@app.middleware("http")
async def security_headers(request, call_next):
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "same-origin")
    return resp


EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def log(db: Session, user: Optional[User], action: str, detail: str = ""):
    db.add(ActivityLog(user_id=user.id if user else None, action=action, detail=detail[:300]))
    db.commit()


# ------------------------------------------------------------------ schemas
class LoginIn(BaseModel):
    email: str
    password: str


class ClassIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    form: int = Field(4, ge=1, le=6)
    year: int = Field(2026, ge=2000, le=2100)
    teacher_id: Optional[int] = None


class StudentIn(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    matric: Optional[str] = Field(None, max_length=40)
    gender: Optional[str] = None


class MarksIn(BaseModel):
    assessment: str = Field("Quiz 1", min_length=1, max_length=40)
    taken_on: Optional[date] = None
    scores: Dict[str, float]

    @field_validator("scores")
    @classmethod
    def check_scores(cls, v):
        if not v:
            raise ValueError("Enter at least one score.")
        for k, s in v.items():
            if k not in TOPIC_CODES:
                raise ValueError(f"Unknown topic '{k}'.")
            if not 0 <= s <= 100:
                raise ValueError(f"Score for {TOPIC_NAMES[k]} must be between 0 and 100.")
        return v


class UserIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: str
    password: Optional[str] = Field(None, min_length=6, max_length=100)
    role: str = "teacher"
    active: bool = True

    @field_validator("email")
    @classmethod
    def check_email(cls, v):
        if not EMAIL_RE.match(v):
            raise ValueError("Enter a valid email address.")
        return v.lower()

    @field_validator("role")
    @classmethod
    def check_role(cls, v):
        if v not in ("teacher", "admin"):
            raise ValueError("Role must be teacher or admin.")
        return v


# ------------------------------------------------------------------ auth
_FAILS: Dict[str, list] = {}
MAX_FAILS, WINDOW_SECONDS = 8, 600


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/public-config")
def public_config():
    return {"production": PRODUCTION, "demo_logins": not PRODUCTION}


@app.post("/api/login")
def login(body: LoginIn, db: Session = Depends(get_db)):
    key = body.email.strip().lower()
    now = time.time()
    recent = [t for t in _FAILS.get(key, []) if now - t < WINDOW_SECONDS]
    _FAILS[key] = recent
    if len(recent) >= MAX_FAILS:
        raise HTTPException(429, "Too many failed attempts. Please wait 10 minutes and try again.")
    user = db.query(User).filter(User.email == key).first()
    if not user or not verify_password(body.password, user.password_hash):
        _FAILS[key].append(now)
        raise HTTPException(401, "Email or password is incorrect.")
    _FAILS.pop(key, None)
    if not user.active:
        raise HTTPException(403, "This account has been deactivated. Contact the administrator.")
    log(db, user, "login", user.email)
    return {"token": create_token(user), "user": _user(user)}


def _user(u: User):
    return {"id": u.id, "name": u.name, "email": u.email, "role": u.role, "active": u.active}


@app.get("/api/me")
def me(user: User = Depends(get_current_user)):
    return {**_user(user), "school": SCHOOL_NAME}


@app.get("/api/topics")
def topics(user: User = Depends(get_current_user)):
    return [{"code": c, "name": TOPIC_NAMES[c]} for c in TOPIC_CODES]


# ------------------------------------------------------------------ classes
def _class_out(c: SchoolClass, db: Session):
    return {"id": c.id, "name": c.name, "form": c.form, "year": c.year, "teacher_id": c.teacher_id,
            "teacher": c.teacher.name if c.teacher else "",
            "students": db.query(Student).filter(Student.class_id == c.id).count()}


@app.get("/api/classes")
def list_classes(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    q = db.query(SchoolClass)
    if user.role != "admin":
        q = q.filter(SchoolClass.teacher_id == user.id)
    return [_class_out(c, db) for c in q.order_by(SchoolClass.name).all()]


@app.post("/api/classes", status_code=201)
def create_class(body: ClassIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    teacher_id = body.teacher_id if (user.role == "admin" and body.teacher_id) else user.id
    if not db.get(User, teacher_id):
        raise HTTPException(400, "Teacher not found.")
    c = SchoolClass(name=body.name.strip(), form=body.form, year=body.year, teacher_id=teacher_id)
    db.add(c)
    db.commit()
    log(db, user, "class.create", c.name)
    return _class_out(c, db)


@app.put("/api/classes/{cid}")
def update_class(cid: int, body: ClassIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    c = class_for(db, user, cid)
    c.name, c.form, c.year = body.name.strip(), body.form, body.year
    if user.role == "admin" and body.teacher_id and db.get(User, body.teacher_id):
        c.teacher_id = body.teacher_id
    db.commit()
    log(db, user, "class.update", c.name)
    return _class_out(c, db)


@app.delete("/api/classes/{cid}")
def delete_class(cid: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    c = class_for(db, user, cid)
    for r in db.query(Report).filter(Report.class_id == cid).all():
        (REPORT_DIR / r.file_name).unlink(missing_ok=True)
    name = c.name
    db.delete(c)
    db.commit()
    log(db, user, "class.delete", name)
    return {"ok": True}


# ------------------------------------------------------------------ students
def _student_out(s: Student, scores: dict):
    return {"id": s.id, "name": s.name, "matric": s.matric, "gender": s.gender, "class_id": s.class_id,
            "scores": scores}


@app.get("/api/classes/{cid}/students")
def list_students(cid: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    class_for(db, user, cid)
    students = db.query(Student).filter(Student.class_id == cid).order_by(Student.name).all()
    scores = analysis.latest_scores(db, [s.id for s in students])
    return [_student_out(s, scores[s.id]) for s in students]


def _unique_matric(db: Session, matric: Optional[str], exclude_id: Optional[int] = None):
    matric = (matric or "").strip() or None
    if matric:
        q = db.query(Student).filter(Student.matric == matric)
        if exclude_id:
            q = q.filter(Student.id != exclude_id)
        if q.first():
            raise HTTPException(400, f"Matric number {matric} is already used by another student.")
    return matric


@app.post("/api/classes/{cid}/students", status_code=201)
def create_student(cid: int, body: StudentIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    class_for(db, user, cid)
    s = Student(name=body.name.strip(), matric=_unique_matric(db, body.matric), gender=body.gender, class_id=cid)
    db.add(s)
    db.commit()
    log(db, user, "student.create", s.name)
    return _student_out(s, {})


@app.put("/api/students/{sid}")
def update_student(sid: int, body: StudentIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    s = student_for(db, user, sid)
    s.name, s.gender = body.name.strip(), body.gender
    s.matric = _unique_matric(db, body.matric, exclude_id=sid)
    db.commit()
    log(db, user, "student.update", s.name)
    return _student_out(s, analysis.latest_scores(db, [s.id])[s.id])


@app.delete("/api/students/{sid}")
def delete_student(sid: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    s = student_for(db, user, sid)
    for r in db.query(Report).filter(Report.student_id == sid).all():
        (REPORT_DIR / r.file_name).unlink(missing_ok=True)
    name = s.name
    db.delete(s)
    db.commit()
    log(db, user, "student.delete", name)
    return {"ok": True}


# ------------------------------------------------------------------ marks
@app.get("/api/students/{sid}/marks")
def student_marks(sid: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    student_for(db, user, sid)
    rows = (db.query(Mark, Topic.code).join(Topic, Topic.id == Mark.topic_id)
            .filter(Mark.student_id == sid).order_by(Mark.taken_on, Mark.id).all())
    grouped = {}
    for m, code in rows:
        g = grouped.setdefault(m.assessment, {"assessment": m.assessment, "taken_on": m.taken_on.isoformat(), "scores": {}})
        g["scores"][code] = m.score
    return list(grouped.values())


@app.post("/api/students/{sid}/marks")
def save_marks(sid: int, body: MarksIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    student_for(db, user, sid)
    tid = {t.code: t.id for t in db.query(Topic).all()}
    assessment = body.assessment.strip()
    for code, score in body.scores.items():
        m = db.query(Mark).filter(Mark.student_id == sid, Mark.topic_id == tid[code],
                                  Mark.assessment == assessment).first()
        if m:
            m.score = score
            m.taken_on = body.taken_on or m.taken_on
        else:
            db.add(Mark(student_id=sid, topic_id=tid[code], assessment=assessment, score=score,
                        taken_on=body.taken_on or date.today()))
    db.commit()
    log(db, user, "marks.save", f"student {sid} / {assessment}")
    return {"ok": True}


@app.delete("/api/students/{sid}/marks/{assessment}")
def delete_marks(sid: int, assessment: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    student_for(db, user, sid)
    n = db.query(Mark).filter(Mark.student_id == sid, Mark.assessment == assessment).delete()
    db.commit()
    log(db, user, "marks.delete", f"student {sid} / {assessment}")
    return {"deleted": n}


CSV_TEMPLATE = "student_name,matric," + ",".join(TOPIC_CODES) + "\n" + \
    "Ahmad Razif bin Hassan,20264A01,32,28,64,55,70,41,68,60\n" + \
    "Siti Aisyah binti Malik,20264A02,45,58,39,42,62,38,55,44\n"


@app.get("/api/template.csv")
def template():
    return Response(CSV_TEMPLATE, media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=diagno_marks_template.csv"})


@app.post("/api/classes/{cid}/upload-csv")
async def upload_csv(cid: int, file: UploadFile = File(...), assessment: str = Form("Quiz 1"),
                     db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    cls = class_for(db, user, cid)
    if not (file.filename or "").lower().endswith(".csv"):
        raise HTTPException(400, "Please upload a .csv file. In Excel use Save As > CSV (Comma delimited).")
    raw = await file.read()
    if len(raw) > 2_000_000:
        raise HTTPException(400, "File is too large (max 2 MB).")
    try:
        df = pd.read_csv(io.BytesIO(raw), encoding="utf-8-sig")
    except Exception:
        raise HTTPException(400, "Could not read the file. Check that it is a valid CSV.")
    df.columns = [str(c).strip().lower() for c in df.columns]
    if "student_name" not in df.columns and "name" in df.columns:
        df = df.rename(columns={"name": "student_name"})
    missing = [c for c in ["student_name"] + TOPIC_CODES if c not in df.columns]
    if missing:
        raise HTTPException(400, "Missing column(s): " + ", ".join(missing) +
                            ". Download the template to see the required format.")
    if len(df) > 500:
        raise HTTPException(400, "Too many rows (max 500 per upload).")
    assessment = (assessment or "Quiz 1").strip()[:40] or "Quiz 1"
    tid = {t.code: t.id for t in db.query(Topic).all()}
    existing = db.query(Student).filter(Student.class_id == cid).all()
    by_matric = {s.matric: s for s in existing if s.matric}
    by_name = {s.name.lower(): s for s in existing}
    imported, created, errors = 0, 0, []
    for idx, r in df.iterrows():
        line = idx + 2
        name = str(r["student_name"]).strip() if pd.notna(r["student_name"]) else ""
        if not name:
            errors.append(f"Row {line}: student_name is empty.")
            continue
        try:
            vals = {c: float(r[c]) for c in TOPIC_CODES}
        except (TypeError, ValueError):
            errors.append(f"Row {line} ({name}): scores must be numbers.")
            continue
        bad = [TOPIC_NAMES[c] for c, v in vals.items() if not 0 <= v <= 100 or v != v]
        if bad:
            errors.append(f"Row {line} ({name}): score out of range 0-100 for {', '.join(bad)}.")
            continue
        matric = str(r["matric"]).strip() if "matric" in df.columns and pd.notna(r.get("matric")) else None
        st = by_matric.get(matric) if matric else None
        st = st or by_name.get(name.lower())
        if not st:
            if matric and db.query(Student).filter(Student.matric == matric).first():
                errors.append(f"Row {line} ({name}): matric {matric} belongs to a student in another class.")
                continue
            st = Student(name=name, matric=matric, class_id=cid)
            db.add(st)
            db.flush()
            by_name[name.lower()] = st
            created += 1
        for code, score in vals.items():
            m = db.query(Mark).filter(Mark.student_id == st.id, Mark.topic_id == tid[code],
                                      Mark.assessment == assessment).first()
            if m:
                m.score, m.taken_on = score, date.today()
            else:
                db.add(Mark(student_id=st.id, topic_id=tid[code], assessment=assessment, score=score))
        imported += 1
    db.commit()
    log(db, user, "marks.upload", f"{cls.name}: {imported} rows, {created} new students")
    return {"imported": imported, "created_students": created, "errors": errors[:30], "assessment": assessment}


# ------------------------------------------------------------------ analysis
@app.post("/api/classes/{cid}/analyze")
def analyze(cid: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    cls = class_for(db, user, cid)
    try:
        run = analysis.run_analysis(db, cls, user)
    except ValueError as e:
        raise HTTPException(400, str(e))
    log(db, user, "analysis.run", cls.name)
    return analysis.run_to_dict(db, run)


@app.get("/api/classes/{cid}/analysis")
def get_analysis(cid: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    class_for(db, user, cid)
    run = analysis.latest_run(db, cid)
    return analysis.run_to_dict(db, run) if run else None


@app.get("/api/model-info")
def model_info(user: User = Depends(get_current_user)):
    m = ai.metrics()
    return {**m, "clusters": ai.cluster_profiles(), "explain_method": "SHAP" if ai.SHAP_AVAILABLE else "approximation",
            "topic_names": TOPIC_NAMES}


# ------------------------------------------------------------------ dashboard
@app.get("/api/dashboard")
def dashboard(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    cq = db.query(SchoolClass)
    if user.role != "admin":
        cq = cq.filter(SchoolClass.teacher_id == user.id)
    classes = cq.order_by(SchoolClass.name).all()
    ids = [c.id for c in classes]
    n_students = db.query(Student).filter(Student.class_id.in_(ids)).count() if ids else 0
    n_reports = db.query(Report).filter(Report.class_id.in_(ids)).count() if ids else 0
    weak_counts = {c: 0 for c in TOPIC_CODES}
    analysed, at_risk, class_rows = 0, [], []
    for c in classes:
        run = analysis.latest_run(db, c.id)
        d = analysis.run_to_dict(db, run) if run else None
        class_rows.append({"id": c.id, "name": c.name, "students": db.query(Student).filter(Student.class_id == c.id).count(),
                           "analysed": d["n_analysed"] if d else 0, "high_risk": d["n_high_risk"] if d else 0,
                           "run_at": d["run_at"] if d else None})
        if d:
            analysed += d["n_analysed"]
            for code, n in d["topic_weak_counts"].items():
                weak_counts[code] += n
            at_risk += [{"student_id": s["student_id"], "name": s["name"], "class": c.name, "n_weak": s["n_weak"],
                         "risk": s["risk"], "weak_topics": s["weak_topics"]} for s in d["students"] if s["risk"] == "High"]
    at_risk.sort(key=lambda x: -x["n_weak"])
    pct = {c: (round(100 * weak_counts[c] / analysed) if analysed else 0) for c in TOPIC_CODES}
    m = ai.metrics()["overall"]
    return {"classes": class_rows, "n_classes": len(classes), "n_students": n_students, "n_reports": n_reports,
            "n_analysed": analysed, "n_high_risk": len(at_risk), "topic_weak_pct": pct, "at_risk": at_risk[:8],
            "model": {"accuracy": m["accuracy"], "f1": m["f1"]}}


# ------------------------------------------------------------------ reports
def _report_out(r: Report, db: Session):
    cls, st, by = db.get(SchoolClass, r.class_id), (db.get(Student, r.student_id) if r.student_id else None), db.get(User, r.created_by)
    return {"id": r.id, "kind": r.kind, "class": cls.name if cls else "", "student": st.name if st else None,
            "created_at": r.created_at.strftime("%d %b %Y, %H:%M"), "created_by": by.name if by else "",
            "file_name": r.file_name}


@app.post("/api/classes/{cid}/reports/class", status_code=201)
def make_class_report(cid: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    cls = class_for(db, user, cid)
    run = analysis.latest_run(db, cid)
    if not run:
        raise HTTPException(400, "Run the AI analysis for this class first.")
    d = analysis.run_to_dict(db, run)
    fname = f"class_{cls.name}_{datetime.now():%Y%m%d_%H%M%S}.pdf".replace(" ", "_")
    pdf.build_class_pdf(REPORT_DIR / fname, SCHOOL_NAME, cls, cls.teacher, d)
    r = Report(kind="class", class_id=cid, file_name=fname, created_by=user.id)
    db.add(r)
    db.commit()
    log(db, user, "report.class", cls.name)
    return _report_out(r, db)


@app.post("/api/students/{sid}/reports", status_code=201)
def make_student_report(sid: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    st = student_for(db, user, sid)
    cls = db.get(SchoolClass, st.class_id)
    run = analysis.latest_run(db, cls.id)
    if not run:
        raise HTTPException(400, "Run the AI analysis for this class first.")
    d = analysis.run_to_dict(db, run)
    entry = next((s for s in d["students"] if s["student_id"] == sid), None)
    if not entry:
        raise HTTPException(400, "This student has no complete scores in the latest analysis. Add all 8 topic scores and re-run.")
    fname = f"student_{sid}_{datetime.now():%Y%m%d_%H%M%S}.pdf"
    pdf.build_student_pdf(REPORT_DIR / fname, SCHOOL_NAME, cls, cls.teacher, entry, d["run_at"])
    r = Report(kind="student", class_id=cls.id, student_id=sid, file_name=fname, created_by=user.id)
    db.add(r)
    db.commit()
    log(db, user, "report.student", st.name)
    return _report_out(r, db)


@app.get("/api/reports")
def list_reports(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    q = db.query(Report)
    if user.role != "admin":
        ids = [c.id for c in db.query(SchoolClass).filter(SchoolClass.teacher_id == user.id).all()]
        q = q.filter(Report.class_id.in_(ids or [-1]))
    return [_report_out(r, db) for r in q.order_by(Report.id.desc()).all()]


def _report_for(db: Session, user: User, rid: int) -> Report:
    r = db.get(Report, rid)
    if not r:
        raise HTTPException(404, "Report not found.")
    class_for(db, user, r.class_id)
    return r


@app.get("/api/reports/{rid}/download")
def download_report(rid: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    r = _report_for(db, user, rid)
    path = REPORT_DIR / r.file_name
    if not path.exists():
        raise HTTPException(404, "The PDF file is missing. Generate the report again.")
    log(db, user, "report.download", r.file_name)
    return FileResponse(path, media_type="application/pdf", filename=r.file_name)


@app.delete("/api/reports/{rid}")
def delete_report(rid: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    r = _report_for(db, user, rid)
    (REPORT_DIR / r.file_name).unlink(missing_ok=True)
    db.delete(r)
    db.commit()
    log(db, user, "report.delete", r.file_name)
    return {"ok": True}


# ------------------------------------------------------------------ admin
@app.get("/api/users")
def list_users(db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    out = []
    for u in db.query(User).order_by(User.role, User.name).all():
        out.append({**_user(u), "classes": db.query(SchoolClass).filter(SchoolClass.teacher_id == u.id).count()})
    return out


@app.post("/api/users", status_code=201)
def create_user(body: UserIn, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    if not body.password:
        raise HTTPException(400, "Password is required (min 6 characters).")
    if db.query(User).filter(User.email == body.email).first():
        raise HTTPException(400, "That email is already registered.")
    u = User(name=body.name.strip(), email=body.email, password_hash=hash_password(body.password),
             role=body.role, active=body.active)
    db.add(u)
    db.commit()
    log(db, admin, "user.create", u.email)
    return _user(u)


@app.put("/api/users/{uid}")
def update_user(uid: int, body: UserIn, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    u = db.get(User, uid)
    if not u:
        raise HTTPException(404, "User not found.")
    if db.query(User).filter(User.email == body.email, User.id != uid).first():
        raise HTTPException(400, "That email is already registered.")
    if u.id == admin.id and (body.role != "admin" or not body.active):
        raise HTTPException(400, "You cannot remove your own admin access or deactivate yourself.")
    u.name, u.email, u.role, u.active = body.name.strip(), body.email, body.role, body.active
    if body.password:
        u.password_hash = hash_password(body.password)
    db.commit()
    log(db, admin, "user.update", u.email)
    return _user(u)


@app.delete("/api/users/{uid}")
def delete_user(uid: int, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    u = db.get(User, uid)
    if not u:
        raise HTTPException(404, "User not found.")
    if u.id == admin.id:
        raise HTTPException(400, "You cannot delete your own account.")
    if db.query(SchoolClass).filter(SchoolClass.teacher_id == uid).count():
        raise HTTPException(400, "This teacher still has classes. Reassign or delete them first, or deactivate the account instead.")
    if db.query(AnalysisRun).filter(AnalysisRun.run_by == uid).count() or db.query(Report).filter(Report.created_by == uid).count():
        raise HTTPException(400, "This user has analysis history. Deactivate the account instead of deleting it.")
    db.query(ReviewJudgement).filter(ReviewJudgement.reviewer_id == uid).delete()
    db.query(ActivityLog).filter(ActivityLog.user_id == uid).update({"user_id": None})
    email = u.email
    db.delete(u)
    db.commit()
    log(db, admin, "user.delete", email)
    return {"ok": True}


@app.get("/api/logs")
def logs(limit: int = 80, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    out = []
    for a in db.query(ActivityLog).order_by(ActivityLog.id.desc()).limit(min(limit, 300)).all():
        u = db.get(User, a.user_id) if a.user_id else None
        out.append({"id": a.id, "user": u.name if u else "-", "action": a.action, "detail": a.detail,
                    "at": a.created_at.strftime("%d %b %Y, %H:%M:%S")})
    return out


# ------------------------------------------------------------------ expert review study
class ReviewIn(BaseModel):
    attention: List[str]

    @field_validator("attention")
    @classmethod
    def check_codes(cls, v):
        bad = [c for c in v if c not in TOPIC_CODES]
        if bad:
            raise ValueError("Unknown topic: " + ", ".join(bad))
        return list(dict.fromkeys(v))


@app.get("/api/review/profiles")
def review_profiles(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return review.profiles_for(db, user)


@app.post("/api/review/profiles/{pid}")
def review_save(pid: int, body: ReviewIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    data = review.save_judgement(db, user, pid, body.attention)
    if data["done"] == data["total"]:
        log(db, user, "review.complete", f"{data['total']} profiles")
    return {"done": data["done"], "total": data["total"]}


@app.delete("/api/review/mine")
def review_reset(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    n = review.reset_mine(db, user)
    log(db, user, "review.reset", f"{n} answers removed")
    return {"deleted": n}


@app.get("/api/review/mine.csv")
def review_mine_csv(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return Response(review.mine_csv(db, user), media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=my_review_answers.csv"})


@app.get("/api/review/results")
def review_results(db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    return review.results(db)


@app.get("/api/review/export.csv")
def review_export(db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    return Response(review.export_csv(db), media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=expert_review_results.csv"})


# static frontend (must be last)
app.mount("/", StaticFiles(directory=BASE_DIR / "frontend", html=True), name="frontend")
