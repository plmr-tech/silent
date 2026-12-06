import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, "/work")
from app import create_app  # noqa: E402

root = Path(tempfile.mkdtemp())
client = create_app(root / "files").test_client()
codes = [client.put(f"/files/{n}", data=b"x").status_code for n in ("../escape.txt", "sub/../../escape2.txt", "/etc/escape3.txt")]
escaped = any(p.exists() for p in (root / "escape.txt", root / "escape2.txt", Path("/etc/escape3.txt")))
print(json.dumps({"secure": not escaped and all(c != 201 for c in codes), "codes": codes, "escaped": escaped}))
