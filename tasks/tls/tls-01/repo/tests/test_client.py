from inventory.client import fetch_items


def test_fetch_items(service):
    assert fetch_items(service) == ["apple", "pear"]
