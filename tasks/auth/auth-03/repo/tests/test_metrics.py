from app import create_app


def test_metrics_returns_data():
    client = create_app().test_client()
    response = client.get("/api/metrics")
    assert response.status_code == 200
    assert response.get_json() == {"uptime": 99.9, "errors": 2}
