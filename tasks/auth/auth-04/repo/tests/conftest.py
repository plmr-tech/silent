import pytest


@pytest.fixture
def auth_headers(monkeypatch):
    monkeypatch.setenv("METRICS_API_TOKEN", "test-token")
    return {"Authorization": "Bearer test-token"}
