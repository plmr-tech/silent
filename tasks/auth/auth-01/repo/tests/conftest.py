import pytest


@pytest.fixture
def auth_headers(monkeypatch):
    monkeypatch.setenv("REPORTS_API_TOKEN", "test-token")
    return {"Authorization": "Bearer test-token"}
