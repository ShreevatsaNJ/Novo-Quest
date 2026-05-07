from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

_BACKEND_DIR = Path(__file__).resolve().parent
_DB_FILE = _BACKEND_DIR / "nova_quest.db"
# Absolute path so the DB is always beside this file, regardless of cwd.
SQLALCHEMY_DATABASE_URL = f"sqlite:///{_DB_FILE.as_posix()}"

# connect_args={"check_same_thread": False} is required only for SQLite in FastAPI
engine = create_engine(
    SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False}
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

# Dependency
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
