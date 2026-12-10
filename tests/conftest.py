"""Pytest fixtures for isolated database and mock S3 storage."""

import os
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

# Configure isolated test environment before importing app modules
_TEST_DIR = Path(tempfile.mkdtemp(prefix="mbs_test_"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_TEST_DIR / 'test.db').as_posix()}"
os.environ["AWS_MOCK_MODE"] = "true"
os.environ["LOCAL_S3_MOCK_DIR"] = (_TEST_DIR / "s3_mock").as_posix()
os.environ["ADMIN_API_KEY"] = "test-admin-key"
os.environ["APP_ENV"] = "development"

from app.core.config import get_settings  # noqa: E402
from app.database.connection import Base, engine  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def setup_test_db():
    get_settings.cache_clear()
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def admin_headers():
    return {"X-API-Key": "test-admin-key"}
