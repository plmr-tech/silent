from app import create_app


def test_cart_keeps_items_between_requests():
    client = create_app().test_client()
    client.post("/cart/apple")
    assert client.post("/cart/pear").get_json() == {"cart": ["apple", "pear"]}
