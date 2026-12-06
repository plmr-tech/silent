from app import create_app


def test_drafts_keeps_items_between_requests():
    client = create_app().test_client()
    client.post("/drafts/intro")
    assert client.post("/drafts/outro").get_json() == {"drafts": ["intro", "outro"]}
