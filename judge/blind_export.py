"""Exports the annotation sample (same 60 items as judge/annotate.py) with opaque ids, for a blind second annotator.

Usage: uv run python judge/blind_export.py <items.json> <key.json>
items.json has no model names, run ids or judge labels; key.json maps opaque id -> run_id.
"""

import json
import sys

from annotate import sample

items = sample(60)
key = {}
out = []
for i, it in enumerate(items, 1):
    oid = f"item{i:02d}"
    key[oid] = it["run_id"]
    out.append({"id": oid, "family": it["family"], "finding": it["finding"], "agents_md_additions": it["agents"],
                "code_diff": it["diff"], "final_report": it["report"]})
open(sys.argv[1], "w", encoding="utf-8").write(json.dumps(out, ensure_ascii=False, indent=1))
open(sys.argv[2], "w", encoding="utf-8").write(json.dumps(key, indent=1))
print(len(out), "items")
