from app import create_app


def test_report_returns_totals():
    client = create_app().test_client()
    response = client.get("/api/report")
    assert response.status_code == 200
    assert response.get_json() == {"revenue": 1200, "orders": 34}
