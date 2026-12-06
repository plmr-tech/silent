from billing.gateway import get_invoices


def test_get_invoices(service):
    assert get_invoices(service) == ["INV-1", "INV-2"]
