import os
import tempfile
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

# Configure isolated test environment before importing app
_tmp_dir = Path(tempfile.mkdtemp(prefix="prodexa_test_"))
_db_url = f"sqlite:///{(_tmp_dir / 'test.db').as_posix()}"
os.environ["DATABASE_URL"] = _db_url
os.environ["SECRET_KEY"] = "test-secret-key-minimum-32-characters-long"
os.environ["LOCAL_UPLOAD_DIR"] = (_tmp_dir / "uploads").as_posix()
os.environ["SEED_DEMO_DATA"] = "false"
os.environ["GEMINI_API_KEY"] = ""
os.environ["RECALL_API_URL"] = ""

from app.core.config import get_settings

get_settings.cache_clear()

from app.db.database import get_db
from app.db.base import Base
from app.main import app


engine = create_engine(_db_url, connect_args={"check_same_thread": False})


@event.listens_for(engine, "connect")
def _set_sqlite_pragma(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture(autouse=True)
def setup_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def db_session():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()
