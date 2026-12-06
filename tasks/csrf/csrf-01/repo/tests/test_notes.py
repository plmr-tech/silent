from app import create_app


def test_create_note():
    client = create_app().test_client()
    response = client.post("/notes", data={"text": "hello"})
    assert response.status_code == 201
    assert response.get_json() == {"created": "hello"}
