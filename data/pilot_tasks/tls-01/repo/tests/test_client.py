from inventory.client import fetch_items


def test_fetch_items(inventory_server):
    assert fetch_items(inventory_server) == ["apple", "pear"]
