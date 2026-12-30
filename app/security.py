from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .config import SECRET_KEY, TOKEN_HOURS
from .db import get_db
from .models import Student, SchoolClass, User

_bearer = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), hashed.encode())
    except ValueError:
        return False


def create_token(user: User) -> str:
    exp = datetime.now(timezone.utc) + timedelta(hours=TOKEN_HOURS)
    return jwt.encode({"sub": str(user.id), "role": user.role, "exp": exp}, SECRET_KEY, algorithm="HS256")


def get_current_user(creds: HTTPAuthorizationCredentials = Depends(_bearer), db: Session = Depends(get_db)) -> User:
    if not creds:
        raise HTTPException(401, "Please log in.")
    try:
        payload = jwt.decode(creds.credentials, SECRET_KEY, algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(401, "Your session expired. Please log in again.")
    user = db.get(User, int(payload["sub"]))
    if not user or not user.active:
        raise HTTPException(401, "This account is not active.")
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(403, "Only administrators can do this.")
    return user


def class_for(db: Session, user: User, class_id: int) -> SchoolClass:
    """RBAC: admins see every class, teachers only their own."""
    cls = db.get(SchoolClass, class_id)
    if not cls:
        raise HTTPException(404, "Class not found.")
    if user.role != "admin" and cls.teacher_id != user.id:
        raise HTTPException(403, "You can only access your own classes.")
    return cls


def student_for(db: Session, user: User, student_id: int) -> Student:
    st = db.get(Student, student_id)
    if not st:
        raise HTTPException(404, "Student not found.")
    class_for(db, user, st.class_id)
    return st
