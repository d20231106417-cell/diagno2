"""Central settings for Diagno. Change SCHOOL_NAME / TOPICS here."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
MODEL_DIR = BASE_DIR / "models"
REPORT_DIR = BASE_DIR / "reports_out"
for _d in (DATA_DIR, MODEL_DIR, REPORT_DIR):
    _d.mkdir(exist_ok=True)

# SQLite by default (zero setup). For PostgreSQL set e.g.
# DATABASE_URL=postgresql+psycopg2://postgres:password@localhost/fyp_mathdb
PRODUCTION = os.getenv("DIAGNO_ENV", "").lower() == "production"
DISABLE_SHAP = os.getenv("DIAGNO_DISABLE_SHAP", "").lower() in ("1", "true", "yes")


def _db_url():
    url = os.getenv("DATABASE_URL", "")
    if url.startswith("postgres://"):
        url = "postgresql+psycopg2://" + url[len("postgres://"):]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg2://" + url[len("postgresql://"):]
    return url or f"sqlite:///{BASE_DIR / 'diagno.db'}"


DATABASE_URL = _db_url()
_DEFAULT_SECRET = "change-this-secret-before-real-use"
SECRET_KEY = os.getenv("DIAGNO_SECRET", _DEFAULT_SECRET)
if PRODUCTION and (SECRET_KEY == _DEFAULT_SECRET or len(SECRET_KEY) < 24):
    raise RuntimeError("Production mode needs DIAGNO_SECRET set to a random value of at least 24 characters.")
TOKEN_HOURS = 8
SCHOOL_NAME = os.getenv("DIAGNO_SCHOOL", "SMK Damansara Damai")

# code (used in CSV columns + model features) -> display name
TOPICS = [
    ("algebra", "Algebra"),
    ("geometri", "Geometry"),
    ("pecahan", "Fractions & Decimals"),
    ("statistik", "Statistics"),
    ("nombor", "Whole Numbers"),
    ("trigonometri", "Trigonometry"),
    ("persamaan", "Linear Equations"),
    ("nisbah", "Ratio & Proportion"),
]
TOPIC_CODES = [c for c, _ in TOPICS]
TOPIC_NAMES = dict(TOPICS)
PASS_MARK = 50
