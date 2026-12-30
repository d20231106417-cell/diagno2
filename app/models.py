"""Database schema (3NF).

users -< classes -< students -< marks >- topics
classes -< analysis_runs -< analysis_results -< topic_predictions >- topics
classes / students -< reports ;  users -< activity_log
"""
from datetime import date, datetime

from sqlalchemy import (Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, String, Text,
                        UniqueConstraint)
from sqlalchemy.orm import relationship

from .db import Base


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    name = Column(String(120), nullable=False)
    email = Column(String(120), unique=True, nullable=False, index=True)
    password_hash = Column(String(200), nullable=False)
    role = Column(String(20), nullable=False, default="teacher")  # teacher | admin
    active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, default=datetime.now)
    classes = relationship("SchoolClass", back_populates="teacher")


class SchoolClass(Base):
    __tablename__ = "classes"
    id = Column(Integer, primary_key=True)
    name = Column(String(40), nullable=False)
    form = Column(Integer, nullable=False, default=4)
    year = Column(Integer, nullable=False, default=2026)
    teacher_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    teacher = relationship("User", back_populates="classes")
    students = relationship("Student", back_populates="school_class", cascade="all, delete-orphan")
    runs = relationship("AnalysisRun", cascade="all, delete-orphan")
    reports = relationship("Report", cascade="all, delete-orphan")


class Student(Base):
    __tablename__ = "students"
    id = Column(Integer, primary_key=True)
    name = Column(String(150), nullable=False)
    matric = Column(String(40), unique=True, nullable=True)
    gender = Column(String(10), nullable=True)
    class_id = Column(Integer, ForeignKey("classes.id"), nullable=False)
    school_class = relationship("SchoolClass", back_populates="students")
    marks = relationship("Mark", cascade="all, delete-orphan")
    results = relationship("AnalysisResult", cascade="all, delete-orphan")
    reports = relationship("Report", cascade="all, delete-orphan")


class Topic(Base):
    __tablename__ = "topics"
    id = Column(Integer, primary_key=True)
    code = Column(String(40), unique=True, nullable=False)
    name = Column(String(80), nullable=False)
    position = Column(Integer, nullable=False)


class Mark(Base):
    __tablename__ = "marks"
    __table_args__ = (UniqueConstraint("student_id", "topic_id", "assessment", name="uq_mark"),)
    id = Column(Integer, primary_key=True)
    student_id = Column(Integer, ForeignKey("students.id"), nullable=False, index=True)
    topic_id = Column(Integer, ForeignKey("topics.id"), nullable=False)
    assessment = Column(String(40), nullable=False)
    score = Column(Float, nullable=False)
    taken_on = Column(Date, nullable=False, default=date.today)


class AnalysisRun(Base):
    __tablename__ = "analysis_runs"
    id = Column(Integer, primary_key=True)
    class_id = Column(Integer, ForeignKey("classes.id"), nullable=False, index=True)
    run_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    run_at = Column(DateTime, default=datetime.now)
    results = relationship("AnalysisResult", cascade="all, delete-orphan")


class AnalysisResult(Base):
    __tablename__ = "analysis_results"
    id = Column(Integer, primary_key=True)
    run_id = Column(Integer, ForeignKey("analysis_runs.id"), nullable=False, index=True)
    student_id = Column(Integer, ForeignKey("students.id"), nullable=False)
    cluster_id = Column(Integer, nullable=False)
    predictions = relationship("TopicPrediction", cascade="all, delete-orphan")


class TopicPrediction(Base):
    __tablename__ = "topic_predictions"
    id = Column(Integer, primary_key=True)
    result_id = Column(Integer, ForeignKey("analysis_results.id"), nullable=False, index=True)
    topic_id = Column(Integer, ForeignKey("topics.id"), nullable=False)
    score = Column(Float, nullable=False)
    weak_probability = Column(Float, nullable=False)
    is_weak = Column(Boolean, nullable=False)
    explanation = Column(Text, nullable=True)  # JSON list of top contributing topics


class Report(Base):
    __tablename__ = "reports"
    id = Column(Integer, primary_key=True)
    kind = Column(String(20), nullable=False)  # student | class
    class_id = Column(Integer, ForeignKey("classes.id"), nullable=False)
    student_id = Column(Integer, ForeignKey("students.id"), nullable=True)
    file_name = Column(String(200), nullable=False)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, default=datetime.now)


class ActivityLog(Base):
    __tablename__ = "activity_log"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    action = Column(String(60), nullable=False)
    detail = Column(String(300), nullable=True)
    created_at = Column(DateTime, default=datetime.now)


class ReviewProfile(Base):
    """A made-up (synthetic) student score profile shown to teachers in the expert review study."""
    __tablename__ = "review_profiles"
    id = Column(Integer, primary_key=True)
    label = Column(String(40), nullable=False)
    scores = relationship("ReviewScore", cascade="all, delete-orphan")


class ReviewScore(Base):
    __tablename__ = "review_scores"
    __table_args__ = (UniqueConstraint("profile_id", "topic_id", name="uq_review_score"),)
    id = Column(Integer, primary_key=True)
    profile_id = Column(Integer, ForeignKey("review_profiles.id"), nullable=False, index=True)
    topic_id = Column(Integer, ForeignKey("topics.id"), nullable=False)
    score = Column(Float, nullable=False)
    sim_weak = Column(Boolean, nullable=False)  # outcome in the simulation (below 50 next assessment)


class ReviewJudgement(Base):
    """One teacher's yes/no answer: does this student need attention in this topic?"""
    __tablename__ = "review_judgements"
    __table_args__ = (UniqueConstraint("reviewer_id", "profile_id", "topic_id", name="uq_review_judgement"),)
    id = Column(Integer, primary_key=True)
    reviewer_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    profile_id = Column(Integer, ForeignKey("review_profiles.id"), nullable=False)
    topic_id = Column(Integer, ForeignKey("topics.id"), nullable=False)
    needs_attention = Column(Boolean, nullable=False)
    created_at = Column(DateTime, default=datetime.now)
