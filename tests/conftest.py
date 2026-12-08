import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import Settings


@pytest.fixture
def client(tmp_path):
    app = create_app(Settings(database=str(tmp_path / "test.sqlite3"), rate_limit=1000))
    with TestClient(app) as client:
        token = client.post("/api/demo-session").json()["token"]
        client.headers["Authorization"] = "Bearer " + token
        yield client


def customer(client):
    response = client.post("/api/drafts", json={"message": "Create a customer; name: Acme; email: orders@acme.example"})
    assert response.status_code == 201, response.text
    return response.json()
