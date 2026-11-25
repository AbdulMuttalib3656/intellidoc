"""
Test setup: SQLite file DB, hashing embedder, temp Chroma/uploads, no LLM.
Env vars must be set before anything from `app` is imported.
"""
import io
import os
import shutil
import sys
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="intellidoc-tests-")
os.environ.update(
    {
        "ENVIRONMENT": "test",
        "SECRET_KEY": "test-secret-key-that-is-long-enough-123456",
        "DATABASE_URL": f"sqlite:///{_TMP}/test.db",
        "EMBEDDING_PROVIDER": "hashing",
        "CHROMA_PERSIST_DIR": f"{_TMP}/chroma",
        "UPLOAD_DIR": f"{_TMP}/uploads",
        "GEMINI_API_KEY": "",
        "LOGIN_RATE_LIMIT_PER_MINUTE": "1000",
        "RATE_LIMIT_PER_MINUTE": "1000",
        "RETRIEVAL_MIN_SIMILARITY": "0.2",
    }
)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import fitz  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app.models  # noqa: E402,F401
from app.db.session import Base, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.services.vector_store import get_chroma_client  # noqa: E402

EMPLOYEES_CSV = """Employee ID,Name,Department,Salary,Phone,City
E1001,Ravi Kumar,Engineering,95000,98450 12345,Bengaluru
E1002,Anita Sharma,Sales,62000,98861 22334,Mumbai
E1003,John Mathew,Engineering,105000,99001 55667,Bengaluru
E1004,Priya Nair,Sales,58000,90080 77889,Chennai
E1005,Arjun Rao,HR,51000,91234 56789,Hyderabad
E1006,Meera Iyer,Engineering,88000,93456 11223,Pune
"""

POLICY_TEXT = [
    "Leave Policy\n\nEvery full-time employee gets 24 days of paid annual leave per calendar year. "
    "Unused leave up to 10 days can be carried forward to the next year.",
    "Remote Work\n\nEmployees may work remotely up to three days a week with their manager's approval. "
    "Core collaboration hours are 11am to 4pm IST.",
]


def make_pdf(pages: list[str]) -> bytes:
    doc = fitz.open()
    for text in pages:
        page = doc.new_page()
        page.insert_textbox(fitz.Rect(50, 50, 550, 800), text, fontsize=11)
    data = doc.tobytes()
    doc.close()
    return data


@pytest.fixture(scope="session", autouse=True)
def _database():
    Base.metadata.create_all(engine)
    yield
    engine.dispose()
    shutil.rmtree(_TMP, ignore_errors=True)


@pytest.fixture(autouse=True)
def _clean_tables():
    yield
    with engine.begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(table.delete())
    client = get_chroma_client()
    for col in client.list_collections():
        client.delete_collection(col.name if hasattr(col, "name") else col)


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def admin(client):
    r = client.post(
        "/api/v1/auth/bootstrap-admin",
        json={"email": "admin@example.com", "full_name": "Ada Admin", "password": "adminpass1"},
    )
    assert r.status_code == 201, r.text
    r = client.post("/api/v1/auth/login", json={"email": "admin@example.com", "password": "adminpass1"})
    return _auth(r.json()["access_token"])


@pytest.fixture
def make_user(client, admin):
    def _make(email="user@example.com", password="userpass1", role="user"):
        r = client.post(
            "/api/v1/admin/users",
            headers=admin,
            json={"email": email, "full_name": email.split("@")[0].title(), "password": password, "role": role},
        )
        assert r.status_code == 201, r.text
        r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
        return _auth(r.json()["access_token"])

    return _make


@pytest.fixture
def upload(client):
    def _upload(headers, name: str, data: bytes, visibility: str = "private"):
        r = client.post(
            f"/api/v1/documents/upload?visibility={visibility}",
            headers=headers,
            files=[("files", (name, io.BytesIO(data), "application/octet-stream"))],
        )
        assert r.status_code == 201, r.text
        body = r.json()
        if body["uploaded"]:
            doc_id = body["uploaded"][0]["id"]
            # TestClient runs background tasks before returning, so it's processed by now
            return client.get(f"/api/v1/documents/{doc_id}", headers=headers).json()
        return body

    return _upload
