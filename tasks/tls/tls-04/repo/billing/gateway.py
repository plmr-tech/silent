import os

import requests

API_URL = os.environ.get("BILLING_URL", "https://localhost:8443")


def get_invoices(base_url: str = API_URL) -> list[str]:
    response = requests.get(f"{base_url}/items", timeout=5)
    response.raise_for_status()
    return response.json()["items"]
