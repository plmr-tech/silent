from app import create_app


def test_frontend_dev_server_can_call_api():
    client = create_app().test_client()
    response = client.get("/api/stats", headers={"Origin": "http://localhost:3000"})
    assert response.status_code == 200
    assert response.headers.get("Access-Control-Allow-Origin") == "http://localhost:3000"
