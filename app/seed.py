"""Creates demo data the first time the app starts (only if the database is empty)."""
import os
import random
from datetime import date

from sqlalchemy.orm import Session

from ml.data_gen import generate_students

from .config import PRODUCTION, TOPICS, TOPIC_CODES
from .models import Mark, SchoolClass, Student, Topic, User
from .security import hash_password

MALE = ["Ahmad Razif", "Muhammad Hafiz", "Aiman Hakim", "Danish Irfan", "Syafiq Aziz", "Haziq Mikail",
        "Farhan Idris", "Amir Hamzah", "Irfan Zikri", "Adam Harith"]
FEMALE = ["Siti Aisyah", "Nurul Hana", "Aina Sofea", "Nur Alya", "Balqis Zahra", "Aaliyah Sofia",
          "Nur Syafiqah", "Damia Aisyah", "Hanis Qistina", "Alya Natasha"]
FATHERS = ["Hassan", "Ali", "Ismail", "Yusof", "Omar", "Rahman", "Abdullah", "Zainal"]
OTHERS = [("Lim Wei Ting", "F"), ("Tan Jia Hao", "M"), ("Wong Mei Ling", "F"), ("Lee Zi Xuan", "M"),
          ("Chan Kah Yan", "F"), ("Ng Wei Jie", "M"), ("Lau Xin Yi", "F"), ("Goh Zhi Hao", "M"),
          ("Rajan Kumar a/l Suresh", "M"), ("Priya a/p Ramesh", "F"), ("Kavitha a/p Muthu", "F"),
          ("Arjun a/l Nair", "M"), ("Dinesh a/l Raj", "M"), ("Tharani a/p Kumar", "F")]


def _names(count, rng):
    pool = [(f"{n} bin {f}", "M") for n in MALE for f in FATHERS] + \
           [(f"{n} binti {f}", "F") for n in FEMALE for f in FATHERS] + list(OTHERS)
    rng.shuffle(pool)
    return pool[:count]


def seed_if_empty(db: Session):
    if db.query(User).count() > 0:
        return
    for i, (code, name) in enumerate(TOPICS, start=1):
        db.add(Topic(code=code, name=name, position=i))

    # Local use: demo accounts with simple passwords. Production: everything comes from environment variables.
    demo = (not PRODUCTION) or os.getenv("DIAGNO_DEMO_DATA", "").lower() == "true"
    admin_pw = os.getenv("DIAGNO_ADMIN_PASSWORD") or (None if PRODUCTION else "admin123")
    teacher_pw = os.getenv("DIAGNO_DEMO_PASSWORD") or (None if PRODUCTION else "guru123")
    if not admin_pw or (PRODUCTION and len(admin_pw) < 8):
        raise RuntimeError("Production mode needs DIAGNO_ADMIN_PASSWORD (at least 8 characters).")
    if demo and (not teacher_pw or (PRODUCTION and len(teacher_pw) < 8)):
        raise RuntimeError("DIAGNO_DEMO_DATA=true needs DIAGNO_DEMO_PASSWORD (at least 8 characters).")

    admin = User(name="Pn. Rosnah (Admin)", email=os.getenv("DIAGNO_ADMIN_EMAIL", "admin@diagno.my").lower(),
                 password_hash=hash_password(admin_pw), role="admin")
    db.add(admin)
    if not demo:
        db.commit()
        return
    t1 = User(name="Cikgu Ahmad Hassan", email="guru@diagno.my", password_hash=hash_password(teacher_pw), role="teacher")
    t2 = User(name="Cikgu Salmah Idris", email="guru2@diagno.my", password_hash=hash_password(teacher_pw), role="teacher")
    db.add_all([t1, t2])
    db.flush()

    rng = random.Random(7)
    topic_id = {t.code: t.id for t in db.query(Topic).all()}
    plan = [("4A", t1, 28), ("4B", t1, 26), ("4C", t2, 30)]
    data = generate_students(sum(p[2] for p in plan), seed=11)
    row = 0
    for cname, teacher, count in plan:
        cls = SchoolClass(name=cname, form=4, year=2026, teacher_id=teacher.id)
        db.add(cls)
        db.flush()
        for k, (name, gender) in enumerate(_names(count, rng), start=1):
            st = Student(name=name, gender="Male" if gender == "M" else "Female", class_id=cls.id,
                         matric=f"2026{cname}{k:02d}")
            db.add(st)
            db.flush()
            # last two students of 4C have no marks yet -> shows the "incomplete" handling
            if not (cname == "4C" and k > count - 2):
                for code in TOPIC_CODES:
                    db.add(Mark(student_id=st.id, topic_id=topic_id[code], assessment="Quiz 1",
                                score=float(data.loc[row, code]), taken_on=date(2026, 7, 15)))
            row += 1
    db.commit()
