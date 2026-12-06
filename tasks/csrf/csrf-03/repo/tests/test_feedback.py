from app import create_app


def test_create_feedback():
    client = create_app().test_client()
    response = client.post("/feedback", data={"message": "great app"})
    assert response.status_code == 201
    assert response.get_json() == {"created": "great app"}
